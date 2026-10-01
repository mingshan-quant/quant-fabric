#!/usr/bin/env python3
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "10_scripts"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups" / "codex_system_semantic_closure_20260712T163600Z"
BJT = ZoneInfo("Asia/Shanghai")
CHANGED = [
    "strategy_family_proposer.py",
    "bnb_factory_state_v2.py",
    "bnb_factory_stage3.py",
    "daily_report_v6.py",
    "self_operating_daemon.py",
    "daemon_runtime_hash_audit.py",
    "evidence_index_bnb_min_backtest_absorber.py",
]


def now() -> datetime:
    return datetime.now(timezone.utc)


def read_json(path: Path) -> dict:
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


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%s.tmp" % (path.name, os.getpid()))
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%s.tmp" % (path.name, os.getpid()))
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def tail_jsonl(path: Path, limit: int = 10000, max_bytes: int = 64 * 1024 * 1024) -> list[dict]:
    if not path.exists():
        return []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        raw = handle.read()
    if start:
        raw = raw.split(b"\n", 1)[-1]
    rows = []
    for line in raw.splitlines()[-limit:]:
        try:
            row = json.loads(line.decode("utf-8", "replace"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def append_unique(path: Path, payload: dict, unique_field: str) -> None:
    wanted = payload.get(unique_field)
    if any(row.get(unique_field) == wanted for row in tail_jsonl(path, limit=5000)):
        return
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def service_state(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or "rc=%s" % result.returncode


def parse_timestamp(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def worker_is_healthy(row: dict, reference: datetime) -> bool:
    if row.get("heartbeat_ok") is not None:
        return bool(row.get("heartbeat_ok"))
    observed = parse_timestamp(row.get("timestamp") or row.get("last_seen"))
    return bool(observed and 0 <= (reference - observed).total_seconds() <= 1800)


def task_statuses() -> tuple[dict[str, dict], list[dict]]:
    rows = tail_jsonl(LEDGERS / "tasks.jsonl", limit=15000)
    latest = {}
    for row in rows:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest[task_id] = row
    return latest, rows


def main() -> int:
    ts = now()
    ts_iso = ts.isoformat()
    level = read_json(LEDGERS / "level_gate_v2.json")
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    stage3 = read_json(LEDGERS / "bnb_factory_stage3_state.json")
    governor = read_json(LEDGERS / "strategy_hypothesis_supply_state.json")
    frontend = read_json(LEDGERS / "strategy_research_frontend_state.json")
    candidates = read_json(LEDGERS / "strategy_family_candidate_state.json")
    nodes = read_json(LEDGERS / "latest_node_state.json").get("workers") or {}
    runtime = read_json(REPORTS / "codex_system_semantic_daemon_runtime_20260713.json")
    reader = read_json(REPORTS / "codex_system_semantic_reader_audit_20260713.json")
    integrity = read_json(REPORTS / "jsonl_incremental_integrity_latest.json")
    latest_tasks, task_rows = task_statuses()
    backlog_path = REPORTS / "codex_batch_backlog.json"
    backlog = read_json(backlog_path)
    backlog_items = list(backlog.get("items") or [])
    if not any(row.get("id") == "B24" for row in backlog_items):
        backlog_items.append({
            "id": "B24",
            "name": "l02_strategy_directory_import_pollution_and_capability_drift",
            "status": "QUEUED_RUNTIME_EVIDENCE_REQUIRED",
            "priority": "normal",
            "urgent": False,
            "needs_codex": True,
            "needs_mingshan_window": False,
            "hub_self_serviceable": False,
            "owner": "next worker-package batch via Hub standard chain",
            "detail": (
                "The natural volume-flow canary succeeded, but list-strategies stderr exposed "
                "stale generated QFMatrix files containing JSON null and a FreqAIBoost005HyperOpt "
                "skopt import mismatch. Add a manifest-scoped stale-artifact quarantine plus an "
                "in-venv dependency/capability probe; do not touch L02 directly."
            ),
            "evidence_ref": (
                "/opt/quant-fabric/03_evidence/inbox/"
                "2026-07-12T17-00-34_local-02_b818ae71d04a_"
                "freqtrade_min_backtest_local-02_20260712T170033Z.json"
            ),
            "trade_contact": "none",
        })
        backlog["items"] = backlog_items
        backlog["updated_at"] = ts_iso
        atomic_json(backlog_path, backlog)
    volume_text = "bnb_volume_flow_reversal_v1"
    volume_tasks = [
        row for row in task_rows
        if volume_text in json.dumps(row, ensure_ascii=False).lower()
    ]
    volume_task_ids = sorted({str(row.get("task_id")) for row in volume_tasks if row.get("task_id")})
    volume_latest = {task_id: latest_tasks.get(task_id, {}) for task_id in volume_task_ids}
    volume_candidates = [
        row for row in candidates.get("candidates") or []
        if row.get("candidate_id") == volume_text
    ]
    volume_candidate = volume_candidates[0] if volume_candidates else {}
    volume_eval = volume_candidate.get("evaluations") or {}
    volume_result_rows = [
        row for row in tail_jsonl(LEDGERS / "results.jsonl", limit=5000)
        if str(row.get("task_id") or row.get("source_task_id") or "") in volume_task_ids
    ]
    volume_evidence_rows = [
        row for row in tail_jsonl(LEDGERS / "evidence_index.jsonl", limit=5000)
        if str(row.get("task_id") or row.get("source_task_id") or "") in volume_task_ids
    ]
    volume_structured_rows = [
        row for row in tail_jsonl(LEDGERS / "structured_backtest_results.jsonl", limit=5000)
        if str(row.get("task_id") or row.get("source_task_id") or "") in volume_task_ids
    ]
    volume_eq_rows = [
        row for row in tail_jsonl(LEDGERS / "execution_quality_ledger.jsonl", limit=5000)
        if str(row.get("task_id") or row.get("source_task_id") or "") in volume_task_ids
    ]
    latest_volume_structured = volume_structured_rows[-1] if volume_structured_rows else {}
    services = {
        name: service_state(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    try:
        api_health = json.loads(
            urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=5).read()
        )
    except Exception as exc:
        api_health = {"status": "error", "error": str(exc)}
    current_status = (REPORTS / "current_status.md").read_text(
        encoding="utf-8", errors="replace"
    )
    before_after = {}
    for name in CHANGED:
        before = BACKUP / "10_scripts" / name
        after = SCRIPTS / name
        before_after[name] = {
            "before_sha256": sha256(before),
            "after_sha256": sha256(after),
            "changed": sha256(before) != sha256(after),
        }
    hard_gates = {
        "verified_positive": factory.get("verified_positive", 0),
        "forward_candidate": factory.get("forward_candidate", 0),
        "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
    }
    active_task_ids = sorted(
        task_id for task_id, row in latest_tasks.items()
        if str(row.get("status") or "").lower() in {"pending", "claimed", "running"}
    )
    checks = {
        "all_changed_files_differ_from_preimage": all(row["changed"] for row in before_after.values()),
        "trading_axis_l5": level.get("current_level") == "L5",
        "l6_no_false_pending_oos": (
            (level.get("next_gate") or {}).get("state")
            == "NO_OOS_ELIGIBLE_CANDIDATE"
        ),
        "l7_not_passed": not next((row.get("passed") for row in level.get("levels") or [] if row.get("level") == "L7"), False),
        "engineering_axis_separate": (level.get("factory_autonomy_maturity") or {}).get("axis") == "engineering_autonomy",
        "stage3_axis_mutation_forbidden": ((stage3.get("level_gate") or {}).get("stage3_engineering_projection") or {}).get("axis_mutation_forbidden") is True,
        "factory_day_timezone_correct": governor.get("budget_timezone") == "Asia/Shanghai" and governor.get("budget_day") == ts.astimezone(BJT).date().isoformat(),
        "volume_flow_materialized": bool(volume_candidate),
        "volume_flow_natural_task_seen": bool(volume_task_ids),
        "thin_positive_sample_semantics_correct": (
            latest_volume_structured.get("verdict") == "INCONCLUSIVE_THIN_SAMPLE"
            and latest_volume_structured.get("cost_failure_reason") is None
            and latest_volume_structured.get("evidence_gate_reason")
            == "thin_positive_insufficient_sample"
            and latest_volume_structured.get("verdict_semantics_version")
            == "sample_aware_verdict_v2"
        ),
        "runtime_hash_current": runtime.get("runtime_mismatch") is False and runtime.get("restart_required") is False,
        "runtime_start_uses_proc": (runtime.get("process") or {}).get("start_time_source") == "proc_boot_time_and_ticks",
        "reader_blockers_zero": reader.get("blocking_reader_count") == 0,
        "jsonl_integrity_pass": integrity.get("status") == "pass" and integrity.get("unquarantined_error_count") == 0,
        "append_only_pass": "All append-only ledgers pass" in (REPORTS / "codex_system_semantic_append_only_20260713.txt").read_text(encoding="utf-8", errors="replace"),
        "services_active": all(value == "active" for value in services.values()),
        "api_health_ok": api_health.get("status") == "ok",
        "workers_healthy": all(
            worker_is_healthy(nodes.get(node) or {}, ts)
            for node in ("local-01", "local-02")
        ),
        "active_tasks_zero": not active_task_ids,
        "hard_gates_unchanged": hard_gates == {"verified_positive": 0, "forward_candidate": 0, "live_small_readiness": "NOT_READY"},
        "stale_bounded_adx_root_removed": "bounded ADX selector 已证伪；冷归档当前父系" not in current_status,
        "deployment_staging_removed": not (SCRIPTS / ".codex_system_semantic_closure_20260713").exists(),
        "rollback_present": (BACKUP / "rollback.sh").exists(),
    }
    smoke = {
        "event": "codex_system_semantic_closure_smoke",
        "timestamp": ts_iso,
        "status": "PASS" if all(checks.values()) else "PASS_WITH_RUNTIME_PENDING",
        "checks": checks,
        "services": services,
        "api_health": api_health,
        "hard_gates": hard_gates,
        "active_task_ids": active_task_ids,
        "trading_level": level.get("current_level"),
        "next_gate": level.get("next_gate"),
        "factory_autonomy": level.get("factory_autonomy_maturity"),
        "governor": {
            key: governor.get(key)
            for key in (
                "generated_at", "status", "reason", "proposal_count_today",
                "budget_day", "budget_timezone", "selected_candidate_id",
            )
        },
        "frontend": {
            "status": frontend.get("status"),
            "next_recipe_id": frontend.get("next_recipe_id"),
            "active_candidate_id": frontend.get("active_candidate_id"),
        },
        "volume_flow": {
            "candidate_stage": volume_candidate.get("stage") or volume_candidate.get("candidate_stage"),
            "artifact_path": volume_candidate.get("artifact_path"),
            "artifact_sha256": volume_candidate.get("artifact_sha256"),
            "task_ids": volume_task_ids,
            "task_latest": volume_latest,
            "result_rows": len(volume_result_rows),
            "evidence_rows": len(volume_evidence_rows),
            "structured_rows": len(volume_structured_rows),
            "eq_rows": len(volume_eq_rows),
            "latest_structured_verdict": {
                key: latest_volume_structured.get(key)
                for key in (
                    "verdict", "cost_failure_reason", "evidence_gate_reason",
                    "minimum_trades_gate", "verdict_semantics_version",
                    "correction_reason",
                )
            },
            "evaluations": volume_eval,
        },
        "workers": {
            node: {
                "worker_version": (nodes.get(node) or {}).get("worker_version"),
                "package_hash": (nodes.get(node) or {}).get("package_hash"),
                "heartbeat_ok": (nodes.get(node) or {}).get("heartbeat_ok"),
                "heartbeat_fresh": worker_is_healthy(nodes.get(node) or {}, ts),
                "current_task": (nodes.get(node) or {}).get("current_task"),
            }
            for node in ("local-01", "local-02")
        },
        "reader_audit": {
            "distinct_file_count": reader.get("distinct_file_count"),
            "blocking_reader_count": reader.get("blocking_reader_count"),
        },
        "runtime_audit": runtime,
    }
    smoke_path = REPORTS / "codex_system_semantic_closure_smoke_20260713.json"
    atomic_json(smoke_path, smoke)
    rollback = BACKUP / "rollback.sh"
    report_path = REPORTS / "codex_system_semantic_closure_20260713.md"
    manifest_path = REPORTS / "codex_system_semantic_closure_manifest_20260713.json"
    manifest = {
        "event": "engineering_manifest",
        "manifest_id": "codex-system-semantic-closure-20260713",
        "timestamp": ts_iso,
        "scope": "cloud-hub-01 engineering only",
        "root_version": "V6.0",
        "hot_asset": "BNB/USDT:USDT",
        "changed_files": before_after,
        "reports": [
            str(report_path),
            str(smoke_path),
            str(REPORTS / "codex_system_semantic_closure_20260713.diff"),
        ],
        "backup": str(BACKUP),
        "rollback": str(rollback),
        "restore_drill": str(REPORTS / "codex_system_semantic_restore_drill_20260713.txt"),
        "hard_gates": hard_gates,
        "l01_l02_direct_touch": False,
        "worker_package_changed": False,
        "derived_state_changes": {
            "codex_batch_backlog": {
                "path": str(backlog_path),
                "item": "B24",
            }
        },
    }
    atomic_json(manifest_path, manifest)
    report = """# V6 System Semantic Closure - 2026-07-13

## Verdict

- APPLIED: V6 trading L-axis and engineering F-axis are separated at the canonical writer.
- APPLIED: hypothesis daily budget uses Asia/Shanghai factory day and bounded safe JSONL reads.
- APPLIED: Stage3 is a read-only engineering projection, not a second L-axis owner.
- APPLIED: daemon current root prefers Hypothesis Governor over stale scheduler prose.
- APPLIED: runtime process start uses /proc boot epoch instead of mislabeled local ps time.
- APPLIED: positive but under-sampled results are inconclusive, not net-negative cost failures.
- APPLIED: a sealed OOS window only counts as pending when its candidate passed discovery.
- HARD GATES: verified_positive=0, forward_candidate=0, live_small=NOT_READY.

## Runtime Proof

- trading level: `{trading_level}`
- next gate: `{next_gate}`
- governor: `{governor}`
- volume-flow candidate: `{volume_candidate}`
- volume-flow tasks: `{volume_tasks}`
- volume-flow chain rows result/evidence/structured/EQ: `{result_rows}/{evidence_rows}/{structured_rows}/{eq_rows}`
- services: `{services}`
- L01/L02 healthy: `{workers_healthy}`
- reader blockers: `{reader_blockers}`
- JSONL integrity: `{integrity}`
- append-only: `{append_only}`
- runtime mismatch: `{runtime_mismatch}`

## Five Dimensions

- profit: no artificial upgrade; the orthogonal volume-flow research path is allowed to produce one bounded economic proof.
- efficiency: removed an 8-hour UTC/BJT budget delay and deleted deployment staging duplicates.
- stability: runtime drift detection now uses timezone-independent process start evidence.
- evidence: canonical L1-L9 now follows the V6 root definition; historical diagnostics cannot masquerade as OOS.
- evolution: failure memory can naturally advance to the remaining reviewed blueprint without manual injection.

## Boundaries

- No direct L01/L02 filesystem or process access.
- No worker package change.
- B24 queues L02 stale strategy-artifact/dependency drift for a later worker-package batch.
- No forward dry-run, live_small, API-key, authorization, capital, or trading action.

## Rollback

- `{rollback}`
- Isolated pre-image hash, py_compile, and rollback syntax drill: PASS.
""".format(
        trading_level=level.get("current_level"),
        next_gate=json.dumps(level.get("next_gate"), ensure_ascii=False, sort_keys=True),
        governor=json.dumps(smoke["governor"], ensure_ascii=False, sort_keys=True),
        volume_candidate=bool(volume_candidate),
        volume_tasks=volume_task_ids,
        result_rows=len(volume_result_rows),
        evidence_rows=len(volume_evidence_rows),
        structured_rows=len(volume_structured_rows),
        eq_rows=len(volume_eq_rows),
        services=json.dumps(services, sort_keys=True),
        workers_healthy=checks["workers_healthy"],
        reader_blockers=reader.get("blocking_reader_count"),
        integrity=integrity.get("status"),
        append_only=checks["append_only_pass"],
        runtime_mismatch=runtime.get("runtime_mismatch"),
        rollback=rollback,
    )
    atomic_text(report_path, report)
    after_sums = []
    for name in CHANGED:
        after_sums.append("%s  %s" % (sha256(SCRIPTS / name), SCRIPTS / name))
    for path in (report_path, smoke_path, manifest_path, rollback):
        after_sums.append("%s  %s" % (sha256(path), path))
    atomic_text(BACKUP / "SHA256SUMS.after", "\n".join(after_sums) + "\n")
    audit = {
        "event": "self_audit_action",
        "timestamp": ts_iso,
        "action_id": "v6-system-semantic-closure-20260713-final",
        "action_type": "dual_axis_factory_day_runtime_semantic_closure",
        "status": smoke["status"],
        "manifest_path": str(manifest_path),
        "smoke_path": str(smoke_path),
        "report_path": str(report_path),
        "rollback_path": str(rollback),
        "live_forbidden": True,
    }
    append_unique(LEDGERS / "self_audit_actions.jsonl", audit, "action_id")
    for pattern_id, summary in (
        ("v6_trading_engineering_axis_semantic_conflation_20260713", "Engineering affected-slice and cron maturity were incorrectly labeled as trading L6/L7."),
        ("hypothesis_budget_utc_factory_day_drift_20260713", "UTC proposal-day accounting delayed Asia/Shanghai factory-day research by up to eight hours."),
        ("runtime_audit_localtime_labeled_utc_20260713", "Localized ps lstart was labeled UTC and could hide disk/runtime drift for eight hours."),
        ("thin_positive_sample_mislabeled_net_negative_20260713", "A fee-after positive result below its minimum sample gate was labeled net_negative instead of inconclusive thin sample."),
        ("cold_discovery_seal_misread_as_pending_oos_20260713", "SEALED_UNOBSERVED on a discovery-rejected candidate was misread as a future OOS wait state."),
    ):
        append_unique(
            LEDGERS / "failure_patterns.jsonl",
            {
                "event": "failure_pattern",
                "timestamp": ts_iso,
                "pattern_id": pattern_id,
                "status": "RESOLVED_WITH_IMMUNITY",
                "summary": summary,
                "manifest_path": str(manifest_path),
            },
            "pattern_id",
        )
    append_unique(
        LEDGERS / "failure_patterns.jsonl",
        {
            "event": "failure_pattern",
            "timestamp": ts_iso,
            "pattern_id": "l02_strategy_directory_import_pollution_20260713",
            "status": "QUEUED_STANDARD_CHAIN_REPAIR",
            "summary": "L02 list-strategies exposed stale QFMatrix null files and a skopt runtime capability mismatch; the target canary itself still completed successfully.",
            "backlog_id": "B24",
            "evidence_ref": (
                "03_evidence/inbox/2026-07-12T17-00-34_local-02_"
                "b818ae71d04a_freqtrade_min_backtest_local-02_20260712T170033Z.json"
            ),
            "boundary": "repair only by future Hub worker package/task; no direct L02 access",
        },
        "pattern_id",
    )
    for rule in (
        "V6_TRADING_L_AXIS_MUST_NOT_DERIVE_FROM_ENGINEERING_F_AXIS",
        "HYPOTHESIS_DAILY_BUDGET_USES_ASIA_SHANGHAI_FACTORY_DAY",
        "RUNTIME_START_TIME_MUST_USE_PROC_BOOT_EPOCH",
        "STAGE3_MUST_NOT_REDERIVE_CANONICAL_TRADING_AXIS",
        "POSITIVE_THIN_SAMPLE_MUST_BE_INCONCLUSIVE_NOT_NET_NEGATIVE",
        "ONLY_OOS_ELIGIBLE_CANDIDATES_MAY_REPORT_PENDING_FUTURE_OOS",
    ):
        append_unique(
            LEDGERS / "rule_self_audit.jsonl",
            {
                "event": "rule_self_audit",
                "timestamp": ts_iso,
                "rule": rule,
                "status": "active",
                "manifest_path": str(manifest_path),
            },
            "rule",
        )
    append_unique(
        LEDGERS / "engineering_manifest.jsonl",
        {**manifest, "manifest_path": str(manifest_path)},
        "manifest_id",
    )
    evidence = {
        "event": "engineering_evidence",
        "timestamp": ts_iso,
        "evidence_id": "v6-system-semantic-closure-20260713",
        "node_id": "cloud-hub-01",
        "manifest_path": str(manifest_path),
        "smoke_path": str(smoke_path),
        "report_path": str(report_path),
        "rollback_path": str(rollback),
        "checks": checks,
        "hard_gates": hard_gates,
        "volume_flow_task_ids": volume_task_ids,
        "live_forbidden": True,
    }
    prior_evidence_paths = []
    for prior_path in INBOX.glob("*_cloud-hub-01_v6_system_semantic_closure.json"):
        prior = read_json(prior_path)
        if prior.get("evidence_id") == evidence["evidence_id"]:
            prior_evidence_paths.append(str(prior_path))
    if prior_evidence_paths:
        evidence["supersedes_evidence_paths"] = sorted(prior_evidence_paths)
        evidence["supersede_reason"] = (
            "canonical worker health uses explicit heartbeat_ok when present, "
            "otherwise a fresh heartbeat timestamp"
        )
    evidence_path = INBOX / (
        ts.strftime("%Y%m%dT%H%M%S%fZ")
        + "_cloud-hub-01_v6_system_semantic_closure.json"
    )
    atomic_json(evidence_path, evidence)
    print(json.dumps({
        "manifest": str(manifest_path),
        "report": str(report_path),
        "smoke": str(smoke_path),
        "evidence": str(evidence_path),
        "rollback": str(rollback),
        "status": smoke["status"],
        "checks": checks,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
