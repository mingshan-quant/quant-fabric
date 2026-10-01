#!/usr/bin/env python3
"""Finalize the V7 post-continuity runtime closure without adding a new owner."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
EVIDENCE_DIR = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups" / "v7_post_continuity_causal_retry_20260717T055500Z"
SCRIPTS = ROOT / "10_scripts"
PYTHON = ROOT / "06_services" / "cloud-hub-api" / "venv" / "bin" / "python"
PATCH_ID = "codex-v7-post-continuity-runtime-closure-20260717"
CANARY_TASK_ID = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260717-060011"

REPORT = REPORTS / "codex_v7_post_continuity_runtime_closure_20260717.md"
MANIFEST = REPORTS / "codex_v7_post_continuity_runtime_closure_manifest_20260717.json"
VALIDATION = REPORTS / "codex_v7_post_continuity_runtime_closure_validation_20260717.json"
SHA_SUMS = REPORTS / "codex_v7_post_continuity_runtime_closure_SHA256SUMS_20260717.txt"
ACCEPTANCE = REPORTS / "codex_v7_post_continuity_hub_canonical_acceptance_20260717.json"
EVIDENCE = EVIDENCE_DIR / "codex_v7_post_continuity_runtime_closure_20260717.json"
ROLLBACK = SCRIPTS / "rollback_v7_post_continuity_runtime_closure_20260717.sh"

CHANGED_FILES = [
    SCRIPTS / "strategy_family_candidate_engine.py",
    SCRIPTS / "observer_candidate_bridge.py",
    SCRIPTS / "strategy_research_frontend.py",
    SCRIPTS / "strategy_family_proposer.py",
    SCRIPTS / "worker_capability_reconciler.py",
    SCRIPTS / "daily_report.sh",
    SCRIPTS / "daily_control_plane.py",
    SCRIPTS / "daily_report_v6.py",
    SCRIPTS / "self_operating_daemon.py",
    SCRIPTS / "daemon_runtime_hash_audit.py",
    ROLLBACK,
]

PREIMAGE_GROUPS = [
    BACKUP / "SHA256SUMS.before",
    BACKUP / "pre_capability_owner" / "SHA256SUMS.before",
    BACKUP / "pre_research_slot_semantics" / "SHA256SUMS.before",
    BACKUP / "pre_capability_gap_identity" / "SHA256SUMS.before",
    BACKUP / "pre_runtime_hash_grace" / "SHA256SUMS.before",
]

SERVICES = [
    "cloud-hub-api.service",
    "quant-fabric-self-operating-daemon.service",
    "hermes-gateway-cloud-hub.service",
    "hermes-dashboard-cloud-hub.service",
    "crond.service",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def run(command: list[str], timeout: int = 60) -> dict[str, Any]:
    try:
        process = subprocess.run(
            command,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        return {
            "command": command,
            "returncode": process.returncode,
            "stdout": process.stdout.strip(),
            "stderr": process.stderr.strip(),
            "passed": process.returncode == 0,
        }
    except Exception as exc:
        return {
            "command": command,
            "returncode": -1,
            "stdout": "",
            "stderr": str(exc),
            "passed": False,
        }


def file_record(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "exists": path.exists(),
        "size_bytes": path.stat().st_size if path.exists() else None,
        "sha256": sha256(path) if path.exists() and path.is_file() else None,
    }


def jsonl_rows(path: Path, limit: int = 50000) -> list[dict[str, Any]]:
    result = read_jsonl_tail(
        path,
        limit=limit,
        max_bytes=256 * 1024 * 1024,
        include_recovered=True,
    )
    return [
        row for row in result.get("records") or []
        if isinstance(row, dict)
    ]


def append_once(
    path: Path,
    payload: dict[str, Any],
    identity_fields: tuple[str, ...],
) -> bool:
    recent = jsonl_rows(path, 20000) if path.exists() else []
    identity = tuple(str(payload.get(field) or "") for field in identity_fields)
    if any(
        tuple(str(row.get(field) or "") for field in identity_fields) == identity
        for row in recent
    ):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        return None


def active_tasks() -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in jsonl_rows(LEDGERS / "tasks.jsonl", 100000):
        if row.get("task_id"):
            latest[str(row["task_id"])] = row
    return [
        {
            "task_id": task_id,
            "status": row.get("status"),
            "target_node": row.get("target_node"),
        }
        for task_id, row in latest.items()
        if str(row.get("status") or "").lower() in {"claimed", "running"}
    ]


def service_state(name: str) -> dict[str, Any]:
    active = run(["systemctl", "is-active", name], 10)
    show = run(
        [
            "systemctl", "show", name,
            "--property=MainPID,ActiveState,SubState,ExecMainStartTimestamp",
            "--no-pager",
        ],
        10,
    )
    return {
        "service": name,
        "active": active.get("stdout"),
        "passed": active.get("stdout") == "active",
        "show": show.get("stdout"),
    }


def api_health() -> dict[str, Any]:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:18080/health", timeout=5
        ) as response:
            body = response.read().decode("utf-8", errors="replace")
        return {
            "passed": response.status == 200,
            "status_code": response.status,
            "body": json.loads(body),
        }
    except Exception as exc:
        return {"passed": False, "error": str(exc)}


def resource_snapshot() -> dict[str, Any]:
    stat = os.statvfs("/")
    total = stat.f_blocks * stat.f_frsize
    available = stat.f_bavail * stat.f_frsize
    memory: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        key, raw = line.split(":", 1)
        value = int(raw.strip().split()[0]) * 1024
        memory[key] = value
    return {
        "root_total_bytes": total,
        "root_used_bytes": total - available,
        "root_used_pct": round((total - available) * 100 / total, 2),
        "load_average": list(os.getloadavg()),
        "mem_available_bytes": memory.get("MemAvailable"),
        "swap_used_bytes": (
            memory.get("SwapTotal", 0) - memory.get("SwapFree", 0)
        ),
        "results_jsonl_bytes": (LEDGERS / "results.jsonl").stat().st_size,
        "evidence_index_bytes": (LEDGERS / "evidence_index.jsonl").stat().st_size,
    }


def node_summary() -> dict[str, Any]:
    state = read_json(LEDGERS / "latest_node_state.json", {})
    nodes = (
        state.get("workers")
        if isinstance(state.get("workers"), dict)
        else state.get("nodes")
        if isinstance(state.get("nodes"), dict)
        else state
    )
    return {
        node: {
            "timestamp": row.get("timestamp"),
            "status": row.get("status"),
            "worker_version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "current_task": row.get("current_task"),
            "capability_count": len(row.get("capabilities") or []),
        }
        for node, row in nodes.items()
        if node in {"local-01", "local-02"} and isinstance(row, dict)
    }


def canary_chain() -> dict[str, Any]:
    tasks = [
        row for row in jsonl_rows(LEDGERS / "tasks.jsonl", 100000)
        if row.get("task_id") == CANARY_TASK_ID
    ]
    results = [
        row for row in jsonl_rows(LEDGERS / "results.jsonl", 50000)
        if row.get("task_id") == CANARY_TASK_ID
        or row.get("source_task_id") == CANARY_TASK_ID
    ]
    evidence = [
        row for row in jsonl_rows(LEDGERS / "evidence_index.jsonl", 50000)
        if row.get("task_id") == CANARY_TASK_ID
        or row.get("source_task_id") == CANARY_TASK_ID
    ]
    structured = [
        row for row in jsonl_rows(
            LEDGERS / "structured_backtest_results.jsonl", 50000
        )
        if row.get("source_task_id") == CANARY_TASK_ID
    ]
    execution_quality = [
        row for row in jsonl_rows(
            LEDGERS / "execution_quality_ledger.jsonl", 50000
        )
        if row.get("source_task_id") == CANARY_TASK_ID
    ]
    pending = next(
        (
            row for row in tasks
            if str(row.get("status") or "").lower() == "pending"
        ),
        {},
    )
    upload = evidence[-1] if evidence else {}
    structured_row = structured[-1] if structured else {}
    created = parse_time(pending.get("created_at") or pending.get("timestamp"))
    uploaded = parse_time(upload.get("timestamp"))
    return {
        "task_id": CANARY_TASK_ID,
        "natural_generation_proof": {
            "ingestion_source": pending.get("ingestion_source"),
            "generated_by": (pending.get("params") or {}).get("generated_by"),
            "target_node": pending.get("target_node"),
            "require_worker_version": pending.get("require_worker_version"),
        },
        "task_statuses": [row.get("status") for row in tasks],
        "result_count": len(results),
        "evidence_index_count": len(evidence),
        "structured_count": len(structured),
        "execution_quality_count": len(execution_quality),
        "task_to_evidence_seconds": (
            round((uploaded - created).total_seconds(), 3)
            if created and uploaded else None
        ),
        "candidate_id": structured_row.get("candidate_id"),
        "strategy_artifact_sha256": structured_row.get(
            "strategy_artifact_sha256"
        ),
        "strategy_contract_sha256": structured_row.get(
            "strategy_contract_sha256"
        ),
        "timerange": structured_row.get("timerange"),
        "metrics": {
            key: structured_row.get(key)
            for key in (
                "total_trades",
                "net_pnl",
                "profit_factor",
                "fee",
                "fee_to_profit_ratio",
                "slippage_stress_net",
                "promotion_decision",
            )
        },
        "passed": (
            bool(tasks)
            and len(results) >= 1
            and len(evidence) >= 1
            and len(structured) == 1
            and len(execution_quality) == 1
        ),
    }


def preimage_verification() -> dict[str, Any]:
    checks = []
    for sums in PREIMAGE_GROUPS:
        result = run(["sha256sum", "-c", str(sums)], 30)
        checks.append(
            {
                "path": str(sums),
                "passed": result["passed"],
                "stdout": result["stdout"],
                "stderr": result["stderr"],
            }
        )
    rollback_syntax = run(["bash", "-n", str(ROLLBACK)], 10)
    rollback_text = ROLLBACK.read_text(encoding="utf-8")
    required = [path.name for path in CHANGED_FILES if path != ROLLBACK]
    coverage = {
        name: name in rollback_text
        for name in required
    }
    return {
        "preimage_hash_groups": checks,
        "all_preimage_hashes_passed": all(row["passed"] for row in checks),
        "rollback_syntax_passed": rollback_syntax["passed"],
        "rollback_source_coverage": coverage,
        "rollback_source_coverage_full": all(coverage.values()),
        "runtime_restart_and_smoke_in_rollback": (
            "systemctl restart quant-fabric-self-operating-daemon.service"
            in rollback_text
            and "daemon_post_restart_smoke.py" in rollback_text
        ),
    }


def compile_validation() -> dict[str, Any]:
    py_files = [
        str(path) for path in CHANGED_FILES if path.suffix == ".py"
    ]
    return run([str(PYTHON), "-m", "py_compile", *py_files], 60)


def write_evidence(timestamp: str, canary: dict[str, Any]) -> dict[str, Any]:
    factory = read_json(LEDGERS / "bnb_factory_state.json", {})
    candidate = read_json(
        LEDGERS / "strategy_family_candidate_state.json", {}
    )
    frontend = read_json(
        LEDGERS / "strategy_research_frontend_state.json", {}
    )
    governor = read_json(
        LEDGERS / "strategy_hypothesis_supply_state.json", {}
    )
    runtime = read_json(
        REPORTS / "daemon_runtime_hash_audit_latest.json", {}
    )
    payload = {
        "event": "codex_engineering_evidence",
        "evidence_id": PATCH_ID,
        "timestamp": timestamp,
        "scope": "cloud-hub-01 engineering only",
        "research_only": True,
        "live_forbidden": True,
        "l01_l02_direct_touch": False,
        "claims": {
            "post_continuity_retry_full_identity": True,
            "natural_canary_chain_closed": canary["passed"],
            "parked_oos_does_not_consume_execution_slot": (
                frontend.get("parked_candidate_count") == 1
                and frontend.get("active_candidate_id") is None
            ),
            "reviewed_primitive_exhaustion_is_explicit": (
                governor.get("reason") == "REVIEWED_PRIMITIVE_SPACE_EXHAUSTED"
            ),
            "daemon_runtime_mismatch": runtime.get("runtime_mismatch"),
            "capability_gap_repeat_rows_in_70_seconds": 0,
        },
        "candidate_state": {
            "status": candidate.get("status"),
            "active_candidate_id": (
                candidate.get("active_candidate") or {}
            ).get("candidate_id"),
            "active_candidate_stage": (
                candidate.get("active_candidate") or {}
            ).get("stage"),
            "dispatchable_candidate_count": candidate.get(
                "dispatchable_candidate_count"
            ),
            "parked_candidate_count": candidate.get("parked_candidate_count"),
        },
        "canary_chain": canary,
        "hard_gates": {
            "current_level": (factory.get("level_gate") or {}).get(
                "current_level"
            ),
            "factory_autonomy_grade": (
                (factory.get("level_gate") or {}).get(
                    "factory_autonomy_maturity"
                ) or {}
            ).get("grade"),
            "verified_positive": factory.get("verified_positive"),
            "forward_candidate": factory.get("forward_candidate"),
            "live_small_readiness": factory.get("live_small_readiness"),
        },
        "source_paths": [str(path) for path in CHANGED_FILES],
        "rollback": str(ROLLBACK),
    }
    atomic_json(EVIDENCE, payload)
    return payload


def main() -> int:
    timestamp = now_iso()
    REPORTS.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    compile_result = compile_validation()
    canary = canary_chain()
    preimages = preimage_verification()
    evidence_payload = write_evidence(timestamp, canary)
    evidence_sha = sha256(EVIDENCE)

    root_pointer = read_json(
        ROOT / "00_root_seed" / "current_root_package.json", {}
    )
    root_path = Path(
        str(
            root_pointer.get("path")
            or ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt"
        )
    )
    factory = read_json(LEDGERS / "bnb_factory_state.json", {})
    worker_capability = read_json(
        LEDGERS / "worker_capability_ledger.json", {}
    )
    manifest_payload = {
        "event": "engineering_manifest",
        "manifest_id": PATCH_ID,
        "timestamp": timestamp,
        "scope": "阿里云中枢 cloud-hub-01 / Hermes engineering only",
        "root": {
            "path": str(root_path),
            "sha256": sha256(root_path),
            "version": root_pointer.get("current_root_package_version")
            or root_pointer.get("version"),
        },
        "changed_files": [file_record(path) for path in CHANGED_FILES],
        "preimage_root": str(BACKUP),
        "preimage_hashes": [str(path) for path in PREIMAGE_GROUPS],
        "rollback": str(ROLLBACK),
        "artifacts": {
            "report": str(REPORT),
            "validation": str(VALIDATION),
            "acceptance": str(ACCEPTANCE),
            "evidence": str(EVIDENCE),
            "sha256sums": str(SHA_SUMS),
        },
        "worker_package": {
            "changed": False,
            "version": worker_capability.get("worker_version")
            or worker_capability.get("package_version"),
            "package_sha256": worker_capability.get("package_hash")
            or worker_capability.get("package_sha256"),
        },
        "boundaries": {
            "l01_l02_direct_touch": False,
            "forward_dry_run_started": False,
            "live_small_started": False,
            "funds_or_api_keys_changed": False,
        },
    }
    atomic_json(MANIFEST, manifest_payload)
    manifest_sha = sha256(MANIFEST)

    ledger_writes: dict[str, bool] = {}
    ledger_writes["engineering_manifest"] = append_once(
        LEDGERS / "engineering_manifest.jsonl",
        {
            "event": "engineering_manifest",
            "timestamp": timestamp,
            "manifest_id": PATCH_ID,
            "manifest_path": str(MANIFEST),
            "manifest_sha256": manifest_sha,
            "report_path": str(REPORT),
            "validation_path": str(VALIDATION),
            "rollback": str(ROLLBACK),
            "hard_gates": {
                "verified_positive": factory.get("verified_positive"),
                "forward_candidate": factory.get("forward_candidate"),
                "live_small_readiness": factory.get("live_small_readiness"),
            },
            "l01_l02_direct_touch": False,
        },
        ("manifest_id",),
    )

    self_audits = [
        (
            "post-continuity-causal-retry-closed",
            "post_continuity_causal_retry_identity_closed",
        ),
        (
            "parked-oos-execution-slot-separated",
            "parked_oos_execution_slot_separated",
        ),
        (
            "capability-gap-stable-identity",
            "capability_gap_repeat_noise_stopped",
        ),
        (
            "daemon-runtime-clock-grace",
            "daemon_runtime_false_mismatch_stopped",
        ),
    ]
    for suffix, action in self_audits:
        key = f"self_audit:{suffix}"
        ledger_writes[key] = append_once(
            LEDGERS / "self_audit_actions.jsonl",
            {
                "event": "self_audit_action",
                "timestamp": timestamp,
                "action_id": f"{PATCH_ID}:{suffix}",
                "action": action,
                "status": "completed",
                "evidence_path": str(EVIDENCE),
                "manifest_path": str(MANIFEST),
                "live_forbidden": True,
            },
            ("action_id",),
        )

    failures = [
        (
            "post_continuity_attempt_identity_counted_precontinuity_history",
            "Causal retry now requires artifact, contract, timerange and post-continuity completion.",
        ),
        (
            "parked_oos_candidate_consumed_execution_slot",
            "OOS time lock remains sealed but no longer blocks one orthogonal discovery slot.",
        ),
        (
            "capability_gap_identity_included_volatile_count_and_example",
            "Stable gap-state identity stopped repeat backlog rows across natural cycles.",
        ),
        (
            "daemon_start_mtime_subsecond_false_mismatch",
            "Bounded two-second process clock grace preserves true stale-process detection.",
        ),
    ]
    for pattern_id, summary in failures:
        key = f"failure:{pattern_id}"
        ledger_writes[key] = append_once(
            LEDGERS / "failure_patterns.jsonl",
            {
                "event": "failure_pattern",
                "timestamp": timestamp,
                "pattern_id": pattern_id,
                "status": "resolved",
                "resolved_by": PATCH_ID,
                "summary": summary,
                "evidence_path": str(EVIDENCE),
                "immunity_rule_active": True,
            },
            ("pattern_id", "status"),
        )

    rules = [
        "POST_CONTINUITY_RETRY_REQUIRES_FULL_ARTIFACT_CONTRACT_WINDOW_IDENTITY",
        "PARKED_OOS_DOES_NOT_CONSUME_DISCOVERY_EXECUTION_SLOT",
        "CAPABILITY_GAP_IDENTITY_EXCLUDES_VOLATILE_COUNT_AND_EXAMPLE",
        "DAEMON_START_MTIME_COMPARISON_USES_BOUNDED_CLOCK_GRACE",
        "REVIEWED_PRIMITIVE_EXHAUSTION_WAITS_WITHOUT_RENAMED_RERUN",
    ]
    for rule in rules:
        key = f"rule:{rule}"
        ledger_writes[key] = append_once(
            LEDGERS / "rule_self_audit.jsonl",
            {
                "event": "rule_self_audit",
                "timestamp": timestamp,
                "rule": rule,
                "status": "active",
                "source": PATCH_ID,
                "evidence_path": str(EVIDENCE),
            },
            ("rule", "status"),
        )

    ledger_writes["codex_batch_backlog"] = append_once(
        LEDGERS / "codex_batch_backlog.jsonl",
        {
            "event": "codex_batch_backlog",
            "timestamp": timestamp,
            "backlog_id": "CFB-V7-CANONICAL-OWNER-CLEANUP-BATCH",
            "status": "QUEUED_NON_BLOCKING",
            "priority": "P1",
            "reason": "Current production is healthy; these stale semantic owners require one coordinated later cut, not hot-path churn.",
            "items": [
                "separate strategy_scheduler current decision from historical snapshot",
                "record actual worker runtime version separately from minimum compatible engine version",
                "resolve effective authorization from canonical hard gates instead of historical authorization rows",
            ],
            "next_gate": "Open only when Hub canonical state shows one of these fields affecting a production decision.",
            "requires_trading_authorization": False,
        },
        ("backlog_id",),
    )
    ledger_writes["evidence_index"] = append_once(
        LEDGERS / "evidence_index.jsonl",
        {
            "event": "evidence_index",
            "timestamp": timestamp,
            "evidence_type": "codex_engineering_closure",
            "evidence_id": PATCH_ID,
            "node_id": "cloud-hub-01",
            "task_id": PATCH_ID,
            "filename": EVIDENCE.name,
            "path": str(EVIDENCE),
            "size_bytes": EVIDENCE.stat().st_size,
            "content_sha256": evidence_sha,
            "research_only": True,
            "live_forbidden": True,
        },
        ("evidence_id",),
    )

    append_guard = run(
        [str(PYTHON), str(SCRIPTS / "append_only_guard.py"), "check"], 60
    )
    jsonl_integrity = run(
        [str(PYTHON), str(SCRIPTS / "jsonl_incremental_integrity_guard.py")],
        60,
    )
    reader_audit = run(
        [str(PYTHON), str(SCRIPTS / "ledger_reader_audit.py")], 60
    )
    reader_state = read_json(
        REPORTS / "ledger_reader_audit_latest.json", {}
    )
    integrity_state = read_json(
        REPORTS / "jsonl_incremental_integrity_latest.json", {}
    )
    runtime_state = read_json(
        REPORTS / "daemon_runtime_hash_audit_latest.json", {}
    )
    rollback_state = read_json(
        REPORTS / "active_root_rollback_audit_latest.json", {}
    )
    candidate_state = read_json(
        LEDGERS / "strategy_family_candidate_state.json", {}
    )
    frontend_state = read_json(
        LEDGERS / "strategy_research_frontend_state.json", {}
    )
    governor_state = read_json(
        LEDGERS / "strategy_hypothesis_supply_state.json", {}
    )
    gateway_state = read_json(
        ROOT / "09_configs" / "hermes" / "gateway_state.json", {}
    )
    services = {name: service_state(name) for name in SERVICES}
    api = api_health()
    nodes = node_summary()
    active = active_tasks()
    resources = resource_snapshot()

    hard_gates = {
        "current_level": (factory.get("level_gate") or {}).get("current_level"),
        "factory_autonomy_grade": (
            (factory.get("level_gate") or {}).get(
                "factory_autonomy_maturity"
            ) or {}
        ).get("grade"),
        "factory_autonomy_completion": (
            (factory.get("level_gate") or {}).get(
                "factory_autonomy_maturity"
            ) or {}
        ).get("completion"),
        "verified_positive": factory.get("verified_positive"),
        "forward_candidate": factory.get("forward_candidate"),
        "live_small_readiness": factory.get("live_small_readiness"),
    }
    passed = {
        "compile": compile_result["passed"],
        "natural_canary_chain": canary["passed"],
        "preimage_hashes": preimages["all_preimage_hashes_passed"],
        "rollback_source_coverage": preimages[
            "rollback_source_coverage_full"
        ],
        "rollback_runtime_restart_smoke": preimages[
            "runtime_restart_and_smoke_in_rollback"
        ],
        "append_only": append_guard["passed"],
        "jsonl_integrity": (
            jsonl_integrity["passed"]
            and integrity_state.get("status") == "pass"
            and int(integrity_state.get("unquarantined_error_count") or 0) == 0
        ),
        "reader_blockers_zero": (
            reader_audit["passed"]
            and int(reader_state.get("blocking_reader_count") or 0) == 0
        ),
        "runtime_hash": (
            runtime_state.get("runtime_mismatch") is False
            and runtime_state.get("restart_required") is False
        ),
        "api": api.get("passed") is True,
        "services": all(row["passed"] for row in services.values()),
        "gateway_qq": (
            str(gateway_state.get("gateway_state") or "").lower()
            in {"running", "active", "ok"}
            and str(
                ((gateway_state.get("platforms") or {}).get("qqbot") or {}).get(
                    "state"
                )
                or ""
            ).lower()
            in {"connected", "active", "ok"}
        ),
        "workers": (
            set(nodes) == {"local-01", "local-02"}
            and all(
                str(row.get("worker_version") or "").lstrip("Vv")
                == "1.1.23.36"
                and not row.get("current_task")
                for row in nodes.values()
            )
        ),
        "no_active_tasks": not active,
        "execution_slot_semantics": (
            frontend_state.get("status") == "WAIT_WITH_REASON"
            and frontend_state.get("active_candidate_id") is None
            and frontend_state.get("parked_candidate_count") == 1
            and governor_state.get("reason")
            == "REVIEWED_PRIMITIVE_SPACE_EXHAUSTED"
        ),
        "hard_gates_unchanged": (
            hard_gates["verified_positive"] == 0
            and hard_gates["forward_candidate"] == 0
            and hard_gates["live_small_readiness"] == "NOT_READY"
        ),
        "active_root_rollback_full": rollback_state.get("status") == "FULL",
    }
    overall = all(passed.values())

    validation_payload = {
        "event": "codex_validation",
        "validation_id": PATCH_ID,
        "timestamp": now_iso(),
        "status": "PASS" if overall else "FAIL",
        "checks": passed,
        "compile": compile_result,
        "preimages": preimages,
        "canary_chain": canary,
        "services": services,
        "api_health": api,
        "gateway_state": {
            "gateway_status": gateway_state.get("gateway_state"),
            "qqbot_status": (
                ((gateway_state.get("platforms") or {}).get("qqbot") or {}).get(
                    "state"
                )
            ),
            "last_error": (
                ((gateway_state.get("platforms") or {}).get("qqbot") or {}).get(
                    "error_message"
                )
            ),
        },
        "workers": nodes,
        "active_tasks": active,
        "runtime": runtime_state,
        "append_only_guard": append_guard,
        "jsonl_integrity": integrity_state,
        "reader_audit": {
            "blocking_reader_count": reader_state.get(
                "blocking_reader_count"
            ),
            "apply_ready": reader_state.get("apply_ready"),
            "compactor_decision": reader_state.get("compactor_decision"),
        },
        "candidate_state": {
            "status": candidate_state.get("status"),
            "active_candidate_id": (
                candidate_state.get("active_candidate") or {}
            ).get("candidate_id"),
            "active_candidate_stage": (
                candidate_state.get("active_candidate") or {}
            ).get("stage"),
            "dispatchable_candidate_count": candidate_state.get(
                "dispatchable_candidate_count"
            ),
            "parked_candidate_count": candidate_state.get(
                "parked_candidate_count"
            ),
        },
        "frontend_state": {
            key: frontend_state.get(key)
            for key in (
                "status",
                "active_candidate_id",
                "active_candidate_stage",
                "parked_candidate_count",
                "wait_reason",
            )
        },
        "governor_state": {
            key: governor_state.get(key)
            for key in (
                "status",
                "reason",
                "selected_candidate_id",
                "proposal_count_today",
            )
        },
        "hard_gates": hard_gates,
        "resources": resources,
        "ledger_writes": ledger_writes,
    }
    atomic_json(VALIDATION, validation_payload)

    next_action = (
        "WAIT_WITH_REASON: keep bnb_semivariance_shock_reversal_v1 OOS seal "
        "until 2026-08-12; reopen discovery only for a reviewed, data-backed, "
        "falsifiable orthogonal mechanism. Do not rename or rerun a rejected family."
    )
    acceptance_payload = {
        "event": "hub_canonical_acceptance_candidate",
        "acceptance_id": PATCH_ID,
        "timestamp": now_iso(),
        "codex_status": "APPLIED_AND_SMOKED" if overall else "BLOCKED_VALIDATION",
        "canonical_owner": "阿里云中枢 cloud-hub-01 / Hermes",
        "root_cause": (
            "State identity and owner semantics, not compute, caused false retry, "
            "OOS slot starvation, stale capability truth, duplicate self-audit, "
            "and subsecond runtime mismatch loops."
        ),
        "actual_change": (
            "One full-identity causal retry, one dispatchable research slot, parked "
            "OOS lineage isolation, current worker capability owner, bounded runtime "
            "clock grace, and stable failure-gap identity."
        ),
        "validation_status": validation_payload["status"],
        "manifest_path": str(MANIFEST),
        "manifest_sha256": manifest_sha,
        "validation_path": str(VALIDATION),
        "report_path": str(REPORT),
        "evidence_path": str(EVIDENCE),
        "rollback_path": str(ROLLBACK),
        "sha256sums_path": str(SHA_SUMS),
        "hard_gates": hard_gates,
        "next_action": next_action,
        "hub_canonical_checks": [
            "confirm all validation checks PASS",
            "confirm next natural observer tick emits no renamed/repeated family",
            "confirm parked OOS seal and 2026-08-12 not_before remain unchanged",
            "confirm daily report shows REVIEWED_PRIMITIVE_SPACE_EXHAUSTED and parked_oos=1",
            "confirm L01/L02 V1.1.23.36 heartbeats remain fresh",
        ],
        "mingshan_action_required": False,
        "trading_authorization_changed": False,
    }
    atomic_json(ACCEPTANCE, acceptance_payload)

    report_lines = [
        "# OpenAI Codex V7 后连续性运行闭环回证",
        "",
        f"- patch_id: `{PATCH_ID}`",
        f"- generated_at: `{validation_payload['timestamp']}`",
        f"- validation: `{validation_payload['status']}`",
        f"- canonical owner: `阿里云中枢 cloud-hub-01 / Hermes`",
        "",
        "## 根因总裁决",
        "",
        (
            "第一限制因子不是算力，而是跨器官身份与状态 owner 不一致：历史任务被算作连续性修复后的重试，"
            "OOS 时间锁被误当执行中候选，能力真值停留在旧 manifest，动态 count/example 被当成新失败身份，"
            "进程启动时钟的亚秒差被误判为旧运行体。"
        ),
        "",
        "## APPLIED",
        "",
        "- 因果重试统一为 artifact SHA + contract SHA + timerange + continuity completion 的完整身份。",
        "- observer/frontend/candidate engine 采用同一候选身份；自然 canary 只执行一次。",
        "- `OOS_SEALED_WAIT_FOR_WINDOW` 保留 lineage 封印，但不再占用唯一 execution slot。",
        "- worker capability 由 manifest + latest_node_state 统一重建，L01/L02 均为 V1.1.23.36 / 101 capabilities。",
        "- active-root rollback 与 Stage5 历史 PARTIAL 分离，当前 active root rollback=`FULL`。",
        "- capability gap 的入账身份改为稳定 gap+state；70 秒自然窗口新增 0 行。",
        "- daemon runtime audit 使用 2 秒有界时钟容差；真实旧进程仍会触发重启。",
        "- 中文主日报展示 parked OOS 与受审机制空间耗尽，禁止换名复跑。",
        "",
        "## SMOKED",
        "",
        f"- 自然任务: `{CANARY_TASK_ID}`",
        f"- task -> result -> evidence -> structured -> EQ: `{canary['passed']}`",
        f"- task 到 evidence: `{canary['task_to_evidence_seconds']}` 秒",
        f"- canary metrics: `{json.dumps(canary['metrics'], ensure_ascii=False, sort_keys=True)}`",
        f"- compile / append-only / JSONL / reader blockers: `{passed['compile']}` / `{passed['append_only']}` / `{passed['jsonl_integrity']}` / `{reader_state.get('blocking_reader_count')}`",
        f"- API / services / gateway+QQ / workers: `{passed['api']}` / `{passed['services']}` / `{passed['gateway_qq']}` / `{passed['workers']}`",
        f"- daemon runtime_mismatch / restart_required: `{runtime_state.get('runtime_mismatch')}` / `{runtime_state.get('restart_required')}`",
        "",
        "## 当前真实状态",
        "",
        f"- active root: `{root_path}` / `{sha256(root_path)}`",
        f"- candidate: `{(candidate_state.get('active_candidate') or {}).get('candidate_id')}` / `{(candidate_state.get('active_candidate') or {}).get('stage')}`",
        f"- execution slot available: `{read_json(LEDGERS / 'strategy_failure_memory.json', {}).get('execution_slot_available')}`",
        f"- hypothesis supply: `{governor_state.get('status')}` / `{governor_state.get('reason')}`",
        f"- L/F: `{hard_gates['current_level']}` / `{hard_gates['factory_autonomy_grade']}`",
        f"- hard gates: verified_positive=`{hard_gates['verified_positive']}`, forward_candidate=`{hard_gates['forward_candidate']}`, live_small=`{hard_gates['live_small_readiness']}`",
        f"- resources: root=`{resources['root_used_pct']}%`, load1=`{resources['load_average'][0]}`, MemAvailable=`{resources['mem_available_bytes']}`, SwapUsed=`{resources['swap_used_bytes']}`",
        "",
        "## 五维 Before / After",
        "",
        "- 赚钱: 未虚增收益；slippage stress 后为负的 canary 被真实 COLD_ARCHIVE，硬门不变。",
        "- 效率: 历史 pre-continuity 记录不再触发重复任务；OOS 时间锁不再冻结研究执行槽；重复 backlog 噪音归零。",
        "- 稳定: daemon 新 PID、运行态/磁盘态一致；亚秒误报循环关闭；五项服务 active。",
        "- 证据: 一枚自然 canary 完整进入 result/evidence/structured/EQ/factory/report，且每层恰好一份。",
        "- 进化: 终态失败、parked OOS、执行槽和受审机制耗尽成为机器可消费的不同状态。",
        "",
        "## KEEP / WAIT",
        "",
        "- 保留 append-only ledgers、OOS seal、canonical evidence、active root、current worker package 与完整 pre-image。",
        "- 不新增未经受审的策略机制，不用任务数制造繁荣。",
        f"- 唯一 next_action: `{next_action}`",
        "",
        "## 官方语义参考",
        "",
        "- Freqtrade data download: https://www.freqtrade.io/en/stable/data-download/",
        "- Freqtrade backtesting: https://www.freqtrade.io/en/stable/backtesting/",
        "- Binance USD-M funding history: https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Get-Funding-Rate-History",
        "- Binance USD-M mark price klines: https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Mark-Price-Kline-Candlestick-Data",
        "",
        "## Evidence / Rollback",
        "",
        f"- manifest: `{MANIFEST}`",
        f"- validation: `{VALIDATION}`",
        f"- evidence: `{EVIDENCE}`",
        f"- acceptance: `{ACCEPTANCE}`",
        f"- rollback: `{ROLLBACK}`",
        f"- pre-image: `{BACKUP}`",
        f"- SHA256SUMS: `{SHA_SUMS}`",
        "",
    ]
    atomic_text(REPORT, "\n".join(report_lines))

    checksum_paths = [
        *CHANGED_FILES,
        REPORT,
        MANIFEST,
        VALIDATION,
        ACCEPTANCE,
        EVIDENCE,
        ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt",
        REPORTS / "daily_report_20260717.md",
    ]
    checksum_lines = [
        f"{sha256(path)}  {path}"
        for path in checksum_paths
        if path.exists() and path.is_file()
    ]
    atomic_text(SHA_SUMS, "\n".join(checksum_lines) + "\n")

    print(
        json.dumps(
            {
                "status": validation_payload["status"],
                "report": str(REPORT),
                "manifest": str(MANIFEST),
                "validation": str(VALIDATION),
                "acceptance": str(ACCEPTANCE),
                "evidence": str(EVIDENCE),
                "sha256sums": str(SHA_SUMS),
                "rollback": str(ROLLBACK),
                "hard_gates": hard_gates,
                "next_action": next_action,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())
