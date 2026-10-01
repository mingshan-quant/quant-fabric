#!/usr/bin/env python3
"""Finalize the adaptive evidence-flow leap with append-only evidence."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/codex_adaptive_evidence_flow_20260715T060500Z"
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
EVIDENCE_INBOX = ROOT / "03_evidence/inbox"
TASK_ID = "codex-adaptive-evidence-flow-system-leap-20260715"
NATURAL_TASK_ID = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260715-063020"
MANIFEST_PATH = REPORTS / "codex_adaptive_evidence_flow_manifest_20260715.json"
REPORT_PATH = REPORTS / "codex_adaptive_evidence_flow_system_leap_20260715.md"

SCRIPT_NAMES = [
    "strategy_family_proposer.py",
    "daily_report_v6.py",
    "third_eye_breathing_cycle.py",
    "v7_root_bilingual_sync.py",
    "evidence_index_parameter_matrix_absorber.py",
    "bnb_factory_state_v2.py",
    "self_operating_daemon.py",
    "hub_cognitive_observer.py",
    "evidence_index_bnb_min_backtest_absorber.py",
    "jsonl_safe_reader.py",
    "cognitive_compute_routing_check.py",
    "model_routing_value_audit.py",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_once(path: Path, key: str, value: str, record: dict) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".codex-adaptive.lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        if str(json.loads(line).get(key) or "") == value:
                            return False
                    except json.JSONDecodeError:
                        continue
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def find_jsonl(path: Path, task_id: str) -> dict:
    found = {}
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(row.get("task_id") or row.get("source_task_id") or "") == task_id:
                found = row
    return found


def service_state(name: str) -> str:
    return subprocess.run(
        ["systemctl", "is-active", name],
        text=True,
        capture_output=True,
        check=False,
    ).stdout.strip() or "unknown"


def changed_file_manifest() -> list[dict]:
    rows = []
    for name in SCRIPT_NAMES:
        target = ROOT / "10_scripts" / name
        preimage = BACKUP / "preimage" / name
        rows.append({
            "path": str(target),
            "preimage": str(preimage),
            "pre_sha256": sha256(preimage),
            "post_sha256": sha256(target),
            "post_size_bytes": target.stat().st_size,
        })
    pointer = ROOT / "00_root_seed/current_root_package.txt"
    pointer_pre = BACKUP / "state/current_root_package.txt"
    rows.append({
        "path": str(pointer),
        "preimage": str(pointer_pre),
        "pre_sha256": sha256(pointer_pre),
        "post_sha256": sha256(pointer),
        "post_size_bytes": pointer.stat().st_size,
    })
    return rows


def main() -> int:
    generated_at = now_iso()
    root_pointer = read_json(ROOT / "00_root_seed/current_root_package.json")
    root_path = Path(root_pointer["path"])
    if sha256(root_path) != root_pointer["sha256"]:
        raise SystemExit("ACTIVE_ROOT_HASH_MISMATCH")

    structured = find_jsonl(LEDGERS / "structured_backtest_results.jsonl", NATURAL_TASK_ID)
    execution_quality = find_jsonl(LEDGERS / "execution_quality_ledger.jsonl", NATURAL_TASK_ID)
    evidence_index = find_jsonl(LEDGERS / "evidence_index.jsonl", NATURAL_TASK_ID)
    if not structured or not execution_quality or not evidence_index:
        raise SystemExit("NATURAL_EVIDENCE_CHAIN_INCOMPLETE")

    factory = read_json(LEDGERS / "bnb_factory_state.json")
    hard_gates = {
        "verified_positive": int(factory.get("verified_positive") or 0),
        "forward_candidate": int(factory.get("forward_candidate") or 0),
        "live_small_readiness": factory.get("live_small_readiness") or "NOT_READY",
    }
    if hard_gates != {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    }:
        raise SystemExit("TRADING_HARD_GATE_DRIFT")

    failures = [
        (
            "fixed_catalog_budget_starved_absorbed_research_flow",
            "Fixed proposal count throttled a healthy evidence loop after terminal absorption.",
            "RESOLVED",
            "Use one bootstrap credit plus one credit per canonical terminal proposal; keep one-open flow and a runaway ceiling.",
        ),
        (
            "transport_timestamps_caused_repeat_control_writes",
            "Transport timestamps and a persistent window guard triggered no-op ranking and ledger churn.",
            "RESOLVED",
            "Fingerprint semantic state only and append control records on state change or bounded heartbeat.",
        ),
        (
            "model_route_decision_misclassified_as_model_usage",
            "No-agent route recommendations were counted as model usage/value events.",
            "RESOLVED",
            "Separate route decision, model_call_executed, actual cost, and hypothetical cost.",
        ),
        (
            "bounded_daily_report_tail_undercounted_history",
            "Bounded tails undercounted daily and seven-day research throughput.",
            "RESOLVED",
            "Use quarantine-aware streaming for historical reporting while keeping hot APIs bounded.",
        ),
        (
            "endpoint_coverage_without_candle_continuity_gate",
            "BNB 1h backtest filled 10.08% missing candles and lacked funding_rate/mark history.",
            "OPEN_ENGINEERING_CANDIDATE",
            "Require candle-continuity and derivatives-history proof before an economic verdict is eligible for promotion.",
        ),
        (
            "l02_strategy_inventory_residue_load_warnings",
            "L02 strategy scan still sees QFMatrix Python null residues and a stale HyperOpt skopt dependency warning.",
            "OPEN_WORKER_PACKAGE_CANDIDATE",
            "Quarantine invalid residue through the standard worker package; never edit the Windows host directly.",
        ),
    ]
    written_failures = []
    for pattern_id, description, status, immunity in failures:
        record = {
            "event": "failure_pattern_observed",
            "timestamp": generated_at,
            "pattern_id": pattern_id,
            "description": description,
            "engineering_status": status,
            "immunity_rule": immunity,
            "source_task_id": NATURAL_TASK_ID,
            "root_version": root_pointer.get("version"),
            "live_forbidden": True,
        }
        if append_once(LEDGERS / "failure_patterns.jsonl", "pattern_id", pattern_id, record):
            written_failures.append(pattern_id)

    rules = [
        ("R_ADAPTIVE_EVIDENCE_CAPACITY", "Terminal canonical evidence replenishes one research credit; one-open flow remains mandatory.", "active"),
        ("R_STATE_CHANGE_ONLY_CONTROL_WRITES", "Derived control ledgers append only on semantic state change or bounded heartbeat.", "active"),
        ("R_DAILY_REPORT_STREAMING_HISTORY", "Historical report windows use safe streaming; hot APIs remain bounded/indexed.", "active"),
        ("R_ROUTE_DECISION_NOT_MODEL_USAGE", "A model recommendation is not usage unless model_call_executed=true and actual cost is recorded.", "active"),
        ("R_DATA_CONTINUITY_BEFORE_ECONOMIC_VERDICT", "Candle continuity plus funding/mark availability must be explicit before promotion.", "registered_candidate"),
    ]
    written_rules = []
    for rule_id, rule, status in rules:
        record = {
            "event": "rule_self_audit",
            "timestamp": generated_at,
            "rule_id": rule_id,
            "rule": rule,
            "status": status,
            "source": "codex_adaptive_evidence_flow_20260715",
        }
        if append_once(LEDGERS / "rule_self_audit.jsonl", "rule_id", rule_id, record):
            written_rules.append(rule_id)

    self_audit = {
        "event": "self_audit_action",
        "timestamp": generated_at,
        "action_id": TASK_ID,
        "action_type": "adaptive_evidence_flow_system_leap",
        "status": "APPLIED_AND_SMOKED",
        "changed_script_count": len(SCRIPT_NAMES),
        "natural_task_id": NATURAL_TASK_ID,
        "natural_result": "ECONOMIC_REJECT",
        "daemon_runtime_reloaded": True,
        "hard_gates": hard_gates,
        "rollback": str(BACKUP / "rollback_adaptive_evidence_flow.py"),
        "live_forbidden": True,
    }
    self_audit_written = append_once(
        LEDGERS / "self_audit_actions.jsonl", "action_id", TASK_ID, self_audit
    )

    changed_files = changed_file_manifest()
    services = {
        name: service_state(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    manifest = {
        "schema_version": "codex_adaptive_evidence_flow_manifest_v1",
        "generated_at": generated_at,
        "task_id": TASK_ID,
        "status": "APPLIED_AND_SMOKED",
        "active_root": {
            "path": str(root_path),
            "version": root_pointer.get("version"),
            "revision": root_pointer.get("review_revision"),
            "sha256": root_pointer.get("sha256"),
            "changed": False,
        },
        "changed_files": changed_files,
        "preimage_complete": all(Path(row["preimage"]).exists() for row in changed_files),
        "rollback": str(BACKUP / "rollback_adaptive_evidence_flow.py"),
        "rollback_semantics": "restore code and noncanonical compatibility pointer; append-only evidence remains audit fact",
        "services": services,
        "runtime_reload": {
            "service": "quant-fabric-self-operating-daemon.service",
            "old_pid": 2636184,
            "new_pid": int(subprocess.run(
                ["systemctl", "show", "quant-fabric-self-operating-daemon.service", "-p", "MainPID", "--value"],
                text=True, capture_output=True, check=True,
            ).stdout.strip()),
        },
        "natural_chain": {
            "task_id": NATURAL_TASK_ID,
            "evidence_indexed": True,
            "structured_absorbed": True,
            "execution_quality_absorbed": True,
            "candidate_id": structured.get("candidate_id"),
            "candidate_stage": structured.get("candidate_stage"),
            "trades": structured.get("closed_trades") or structured.get("total_trades"),
            "net_after_fee": structured.get("net_after_fee"),
            "profit_factor": structured.get("profit_factor"),
            "slippage_stress_net": structured.get("slippage_stress_net"),
            "candidate_gate_passed": structured.get("candidate_gate_passed"),
        },
        "hard_gates": hard_gates,
        "smoke": {
            "py_compile": str(BACKUP / "smoke/py_compile.json"),
            "warm_idempotency": str(BACKUP / "smoke/warm_idempotency_final.json"),
            "candidate_refresh": str(BACKUP / "candidate_refresh_smoke.json"),
            "factory_refresh": str(BACKUP / "factory_refresh_smoke.json"),
            "proposer_post_absorption": str(BACKUP / "proposer_post_absorption_dryrun.json"),
            "daily_report": str(ROOT / "04_reports/daily_report_20260715.md"),
        },
        "next_engineering_candidates": [
            "data_continuity_gate_for_ohlcv_funding_mark",
            "l02_invalid_strategy_residue_quarantine_via_worker_package",
        ],
        "not_touched": [
            "local-01 Windows filesystem",
            "local-02 Windows filesystem",
            "worker package",
            "strategy trading logic",
            "authorization_scope",
            "forward dry-run",
            "live_small",
            "funds",
            "API keys",
        ],
    }
    atomic_json(MANIFEST_PATH, manifest)
    shutil.copy2(MANIFEST_PATH, BACKUP / "manifest.json")

    report = f"""# Codex Adaptive Evidence Flow System Leap - 2026-07-15

## Verdict

- APPLIED: 12 production scripts and the noncanonical text pointer were changed with complete preimages.
- SMOKED: a natural observer task was generated, claimed by local-02, executed, indexed, structured, and absorbed into EQ.
- ECONOMIC RESULT: {structured.get('closed_trades') or structured.get('total_trades')} trades, net_after_fee={structured.get('net_after_fee')}, PF={structured.get('profit_factor')}, stress_net={structured.get('slippage_stress_net')}; candidate rejected.
- HARD GATES: verified_positive=0, forward_candidate=0, live_small=NOT_READY.

## Root Causes Closed

1. Fixed catalog budget starved an already-absorbed research loop.
2. Transport timestamps and persistent guards caused repeated no-op writes.
3. Route recommendations were mixed with actual model use and cost.
4. Bounded report tails undercounted historical throughput.
5. Worker idle was treated as under-utilization even when no executable work existed.
6. Derived terminal evidence could briefly lead frontend/governor snapshots and mislead the report.

## Runtime Proof

- Natural task: `{NATURAL_TASK_ID}`
- Candidate: `{structured.get('candidate_id')}` -> `COLD_ARCHIVE_DISCOVERY_REJECT`
- Evidence: `{evidence_index.get('stored_as')}`
- Absorbed at: `{structured.get('absorbed_at')}`
- Daemon reloaded under systemd; active task count was zero before restart.
- Stable warm idempotency: PASS with zero deltas across density, model usage, rules, five-dimension, self-audit, parameter manifest, and scheduler hash.
- Daily report uses quarantine-aware streaming and labels control-plane refresh lag instead of displaying a terminal candidate as active.

## New Findings

- BNB 1h source filled 10.08% missing candles during the natural run.
- BNB funding_rate and mark 1h histories were missing.
- L02 strategy scan exposed stale QFMatrix `null` files and a stale HyperOpt `skopt` warning.
- These are registered as the next engineering candidates; no direct worker-host edits were made.

## Evidence And Recovery

- Manifest: `{MANIFEST_PATH}`
- Backup: `{BACKUP}`
- Rollback: `{BACKUP / 'rollback_adaptive_evidence_flow.py'}`
- Daily report: `{ROOT / '04_reports/daily_report_20260715.md'}`
- Active root remained `{root_pointer.get('review_revision')}` / `{root_pointer.get('sha256')}`.
"""
    atomic_text(REPORT_PATH, report)

    evidence_payload = {
        "event": "codex_engineering_evidence",
        "created_at": generated_at,
        "task_id": TASK_ID,
        "evidence_type": "adaptive_evidence_flow_system_leap",
        "status": "APPLIED_AND_SMOKED",
        "manifest": str(MANIFEST_PATH),
        "manifest_sha256": sha256(MANIFEST_PATH),
        "report": str(REPORT_PATH),
        "report_sha256": sha256(REPORT_PATH),
        "natural_task_id": NATURAL_TASK_ID,
        "natural_evidence_sha256": evidence_index.get("content_sha256"),
        "hard_gates": hard_gates,
        "rollback": str(BACKUP / "rollback_adaptive_evidence_flow.py"),
        "root_sha256": root_pointer.get("sha256"),
        "live_forbidden": True,
    }
    evidence_name = "2026-07-15T06-50-00_cloud-hub-01_codex_adaptive_evidence_flow_system_leap.json"
    evidence_path = EVIDENCE_INBOX / evidence_name
    atomic_json(evidence_path, evidence_payload)
    evidence_row = {
        "event": "evidence_upload",
        "timestamp": generated_at,
        "node_id": "cloud-hub-01",
        "task_id": TASK_ID,
        "evidence_type": evidence_payload["evidence_type"],
        "filename": evidence_name,
        "stored_as": evidence_name,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": sha256(evidence_path),
        "source": "OpenAI Codex",
    }
    evidence_index_written = append_once(
        LEDGERS / "evidence_index.jsonl", "task_id", TASK_ID, evidence_row
    )

    before_lines = []
    after_lines = []
    for row in changed_files:
        before_lines.append(f"{row['pre_sha256']}  {row['preimage']}")
        after_lines.append(f"{row['post_sha256']}  {row['path']}")
    for path in (MANIFEST_PATH, REPORT_PATH, evidence_path, BACKUP / "rollback_adaptive_evidence_flow.py"):
        after_lines.append(f"{sha256(path)}  {path}")
    atomic_text(BACKUP / "SHA256SUMS.before", "\n".join(sorted(before_lines)) + "\n")
    atomic_text(BACKUP / "SHA256SUMS.after", "\n".join(sorted(after_lines)) + "\n")

    summary = {
        "status": "APPLIED_AND_SMOKED",
        "manifest": str(MANIFEST_PATH),
        "report": str(REPORT_PATH),
        "evidence": str(evidence_path),
        "evidence_index_written": evidence_index_written,
        "self_audit_written": self_audit_written,
        "failure_patterns_written": written_failures,
        "rules_written": written_rules,
        "hard_gates": hard_gates,
        "rollback": str(BACKUP / "rollback_adaptive_evidence_flow.py"),
    }
    atomic_json(BACKUP / "finalization_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
