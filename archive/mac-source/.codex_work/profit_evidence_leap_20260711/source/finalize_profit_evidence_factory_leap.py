#!/usr/bin/env python3
"""Generate canonical-review materials for the V6 profit-evidence factory leap."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups/codex_profit_evidence_factory_leap_20260711_20260710T163515Z"
DELIVERY_ID = "codex_profit_evidence_factory_leap_v2_20260711"
REPORT = REPORTS / "codex_profit_evidence_factory_leap_report_20260711.md"
MANIFEST = REPORTS / "codex_profit_evidence_factory_leap_manifest_20260711.json"
TASK_IDS = [
    "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260710-231610",
    "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260710-232320",
    "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260710-234650",
    "daemon-manifest-check-selfupdate-local-01-20260710-v112331-001",
    "daemon-manifest-check-selfupdate-local-02-20260710-v112331-001",
    "daemon-manifest-check-selfupdate-local-01-20260711-v112332-001",
    "daemon-manifest-check-selfupdate-local-02-20260711-v112332-001",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_once(path: Path, payload: dict[str, Any]) -> None:
    recent = read_jsonl_tail(path, limit=5000, max_bytes=8 * 1024 * 1024, include_recovered=True)
    if any(row.get("delivery_id") == DELIVERY_ID and row.get("event") == payload.get("event") for row in recent.get("records") or []):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def systemd_state(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def latest_by_task(path: Path) -> dict[str, dict[str, Any]]:
    result = read_jsonl_tail(path, limit=20000, max_bytes=64 * 1024 * 1024, include_recovered=True)
    latest = {}
    for row in result.get("records") or []:
        task_id = str(row.get("task_id") or "")
        if task_id in TASK_IDS:
            latest[task_id] = row
    return latest


def compact_task_status(
    task: dict[str, Any],
    result: dict[str, Any],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    structured = (
        details.get("structured_backtest_result")
        if isinstance(details.get("structured_backtest_result"), dict)
        else {}
    )
    return {
        "task": {
            key: task.get(key)
            for key in (
                "task_id", "task_type", "target_node", "status", "result_status",
                "created_at", "claimed_at", "completed_at", "source_metric",
            )
            if task.get(key) is not None
        },
        "contract": {
            key: params.get(key)
            for key in (
                "candidate_id", "candidate_stage", "task_family", "pair",
                "timeframe", "timeframes", "timerange", "strategy_class",
                "strategy_file_sha256", "dedup_key", "research_only",
                "live_forbidden", "deploy_forbidden", "dry_run_forbidden",
            )
            if params.get(key) is not None
        },
        "result": {
            "status": result.get("status"),
            "summary": result.get("summary"),
            "status_ok": details.get("status_ok"),
            "result_status": details.get("result_status"),
            "failure_reason": details.get("failure_reason"),
            "backfill_complete": details.get("backfill_complete"),
            "coverage_pct": details.get("coverage_pct"),
            "structured": {
                key: structured.get(key)
                for key in (
                    "strategy", "pair", "timeframe", "timerange", "total_trades",
                    "profit_total_abs", "profit_factor", "max_drawdown",
                    "fee_estimate", "fee_ratio", "exit_reason_counts",
                    "unknown_ratio", "export_file_hash",
                )
                if structured.get(key) is not None
            },
        },
        "evidence": {
            key: evidence.get(key)
            for key in (
                "event", "task_id", "node_id", "evidence_type", "stored_as",
                "content_sha256", "size_bytes", "timestamp",
            )
            if evidence.get(key) is not None
        },
    }


def file_manifest() -> list[dict[str, Any]]:
    paths = [
        ROOT / "10_scripts/safe_task_ingestion.py",
        ROOT / "10_scripts/observer_candidate_bridge.py",
        ROOT / "10_scripts/hypothesis_execution_gate.py",
        ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py",
        ROOT / "10_scripts/bnb_factory_state_v2.py",
        ROOT / "10_scripts/v6_evolution_shadow.py",
        ROOT / "10_scripts/daily_report_v6.py",
        ROOT / "10_scripts/strategy_family_candidate_engine.py",
        ROOT / "09_configs/hermes/scripts/bnb_factory_state_refresh.sh",
        ROOT / "11_packages/strategy_family_candidates/BNBVolatilitySqueezeBreakoutV1.py",
        ROOT / "11_packages/strategy_family_candidates/bnb_volatility_squeeze_breakout_v1.contract.json",
        ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
        ROOT / "11_packages/local-worker-client_windows_v1.zip",
        ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ]
    return [
        {"path": str(path), "size_bytes": path.stat().st_size, "sha256": sha256(path)}
        for path in paths if path.is_file()
    ]


def main() -> int:
    timestamp = now_iso()
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    candidate = read_json(LEDGERS / "strategy_family_candidate_state.json")
    nodes = read_json(LEDGERS / "latest_node_state.json")
    worker_manifest = read_json(ROOT / "11_packages/local-worker-client_windows_v1_manifest.json")
    task_rows = latest_by_task(LEDGERS / "tasks.jsonl")
    result_rows = latest_by_task(LEDGERS / "results.jsonl")
    evidence_rows = latest_by_task(LEDGERS / "evidence_index.jsonl")
    services = {
        name: systemd_state(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond",
        )
    }
    integrity = {}
    for name in ("tasks.jsonl", "results.jsonl", "evidence_index.jsonl", "execution_quality_ledger.jsonl"):
        checked = read_jsonl_tail(
            LEDGERS / name, limit=20000, max_bytes=64 * 1024 * 1024, include_recovered=True
        )
        integrity[name] = {
            "records_checked": len(checked.get("records") or []),
            "errors": checked.get("errors") or [],
            "quarantined": len(checked.get("quarantined") or []),
        }
    workers = nodes.get("workers") or {}
    hard_gates = {
        "verified_positive": factory.get("verified_positive", 0),
        "forward_candidate": factory.get("forward_candidate", 0),
        "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
    }
    active_candidate = candidate.get("active_candidate") or {}
    candidate_evaluations = active_candidate.get("evaluations") or {}
    discovery_evaluation = candidate_evaluations.get("discovery") or {}
    payload = {
        "event": "engineering_manifest",
        "delivery_id": DELIVERY_ID,
        "timestamp": timestamp,
        "scope": "cloud-hub-01 engineering plus standard worker package/task/evidence chain",
        "files": file_manifest(),
        "backup_path": str(BACKUP),
        "rollback_path": str(BACKUP / "rollback_profit_evidence_factory_leap.sh"),
        "narrow_worker_rollback_path": str(
            BACKUP / "rollback_worker_v112332_to_v112331.sh"
        ),
        "candidate_state": candidate,
        "candidate_outcome": {
            "stage": active_candidate.get("stage"),
            "evaluation": discovery_evaluation,
            "decision": "reject_thin_positive_before_oos"
            if active_candidate.get("stage") == "COLD_ARCHIVE_DISCOVERY_REJECT"
            else "state_machine_decides",
        },
        "task_status": {
            task_id: compact_task_status(
                task_rows.get(task_id) or {},
                result_rows.get(task_id) or {},
                evidence_rows.get(task_id) or {},
            )
            for task_id in TASK_IDS
        },
        "worker_package": {
            "worker_version": worker_manifest.get("worker_version"),
            "package_hash": worker_manifest.get("package_hash"),
            "source_hash": worker_manifest.get("source_hash"),
            "local_01_version": (workers.get("local-01") or {}).get("worker_version"),
            "local_02_version": (workers.get("local-02") or {}).get("worker_version"),
        },
        "services": services,
        "jsonl_integrity": integrity,
        "hard_gates": hard_gates,
        "official_method_sources": [
            "https://www.freqtrade.io/en/stable/lookahead-analysis/",
            "https://docs.freqtrade.io/en/stable/recursive-analysis/",
            "https://docs.freqtrade.io/en/stable/backtesting/",
            "https://www.freqtrade.io/en/stable/hyperopt/",
        ],
        "canonical_acceptance_required": True,
        "direct_windows_access": False,
        "trading_authorization_changed": False,
    }
    atomic_json(MANIFEST, payload)
    after = BACKUP / "SHA256SUMS.after"
    after.write_text(
        "".join(f"{item['sha256']}  {item['path']}\n" for item in payload["files"]),
        encoding="utf-8",
    )
    lines = [
        "# Codex Profit-Evidence Factory Leap 20260711",
        "",
        "## Decision",
        "",
        "The runtime was healthy but produced maintenance evidence instead of new strategy-family evidence. The patch adds one hash-pinned, bounded artifact progression and turns a real no-data failure into a single backfill dependency instead of a blind retry.",
        "",
        "## Applied",
        "",
        "- Dynamic strategy artifact registry and AST/hash/window pre-emit gate.",
        "- One-candidate discovery -> disjoint OOS -> bias/walk-forward review state machine.",
        "- Observer task writes now use locked safe_task_ingestion rather than raw dual JSONL append.",
        "- 1h artifact evidence can enter structured/EQ/factory/report with candidate lineage retained.",
        "- Worker V1.1.23.32 adds actual timerange coverage preflight, correct class scanning, and research-only gate semantics.",
        "- Three obsolete BTC strategy files are removed from the BNB-only worker package.",
        "- HOT absorber classifies expired/missing COLD evidence as an audited skip rather than a current-chain failure.",
        "- Observer now exposes a non-mutating --help/--dry-run interface; the daily report shows the actual artifact gate stage.",
        "- When both the parent and active artifact are COLD, cross-day fee/regime/capability/data-check churn is suppressed instead of being regenerated by date-based dedup.",
        "",
        "## Runtime evidence",
        "",
    ]
    for task_id in TASK_IDS:
        task = task_rows.get(task_id) or {}
        result = result_rows.get(task_id) or {}
        details = result.get("details") if isinstance(result.get("details"), dict) else {}
        lines.append(
            f"- `{task_id}`: task={task.get('status') or 'UNKNOWN'}, result={result.get('status') or 'PENDING'}, failure={details.get('failure_reason') or 'none'}, evidence={bool(evidence_rows.get(task_id))}."
        )
    lines.extend([
        "",
        "## Strategy-family outcome",
        "",
        f"- state: `{active_candidate.get('stage') or 'UNKNOWN'}`",
        f"- evaluation: `{json.dumps(discovery_evaluation, ensure_ascii=False, sort_keys=True)}`",
        "- A positive in-sample result with 9 trades failed the frozen 20-trade sample gate; it was cold-archived before OOS and did not affect hard gates.",
    ])
    lines.extend([
        "",
        "## Safety",
        "",
        f"- hard gates: `{json.dumps(hard_gates, ensure_ascii=False, sort_keys=True)}`",
        f"- services: `{json.dumps(services, ensure_ascii=False, sort_keys=True)}`",
        "- No funds, API keys, authorization scope, forward dry-run, live_small or live execution were changed.",
        "",
        "## Review",
        "",
        f"- manifest: `{MANIFEST}`",
        f"- backup: `{BACKUP}`",
        f"- rollback: `{BACKUP / 'rollback_profit_evidence_factory_leap.sh'}`",
        f"- narrow worker rollback: `{BACKUP / 'rollback_worker_v112332_to_v112331.sh'}`",
        "- Hub canonical review must verify worker self-update, task evidence, structured/EQ absorption, factory state and the unchanged hard gates.",
        "",
    ])
    REPORT.write_text("\n".join(lines), encoding="utf-8")

    base = {
        "delivery_id": DELIVERY_ID,
        "timestamp": timestamp,
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
        "hard_gates": hard_gates,
    }
    append_once(LEDGERS / "engineering_manifest.jsonl", {**base, "event": "engineering_manifest", "status": "applied_pending_canonical_review"})
    append_once(LEDGERS / "self_audit_actions.jsonl", {**base, "event": "self_audit_action", "action": "new_family_artifact_pipeline_and_data_dependency_gate", "status": "completed"})
    append_once(LEDGERS / "failure_patterns.jsonl", {
        **base,
        "event": "failure_pattern_observed",
        "pattern_id": "strategy_family_artifact_execution_gates_20260711",
        "observations": [
            {
                "root_cause": "data_prepare treated file existence as fixed timerange coverage",
                "immunity_rule": "V1.1.23.31 requires first/last candle coverage for every requested timeframe before Freqtrade process launch.",
            },
            {
                "root_cause": "a high-PF in-sample candidate can still be statistically thin",
                "immunity_rule": "Reject discovery before OOS when any frozen gate, including minimum trade count, fails.",
            },
            {
                "root_cause": "date-based dedup regenerated dead-parent research axes after UTC rollover",
                "immunity_rule": "When both parent and active artifact are COLD, suppress repeat fee/regime/capability/data-check axes until a new hashed artifact exists.",
            },
        ],
    })
    append_once(LEDGERS / "rule_self_audit.jsonl", {**base, "event": "rule_self_audit", "rule": "NEW_STRATEGY_FAMILY_REQUIRES_HASHED_ARTIFACT_FIXED_DISCOVERY_DISJOINT_OOS", "status": "active"})

    INBOX.mkdir(parents=True, exist_ok=True)
    evidence_path = INBOX / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}_cloud-hub-01_{DELIVERY_ID}.json"
    evidence = {**payload, "event": "engineering_evidence", "report_path": str(REPORT), "manifest_path": str(MANIFEST)}
    atomic_json(evidence_path, evidence)
    append_once(LEDGERS / "evidence_index.jsonl", {
        "event": "evidence_upload",
        "delivery_id": DELIVERY_ID,
        "timestamp": timestamp,
        "node_id": "cloud-hub-01",
        "task_id": DELIVERY_ID,
        "evidence_type": "profit_evidence_factory_leap",
        "source": "openai_codex",
        "filename": evidence_path.name,
        "stored_as": evidence_path.name,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": sha256(evidence_path),
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
    })
    print(json.dumps({
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
        "evidence_path": str(evidence_path),
        "backup_path": str(BACKUP),
        "rollback_path": str(BACKUP / "rollback_profit_evidence_factory_leap.sh"),
        "hard_gates": hard_gates,
        "services": services,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
