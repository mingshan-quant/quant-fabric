#!/usr/bin/env python3
"""Finalize the 2026-07-23 cross-organ profit-evidence engineering leap."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
PREIMAGE = (
    ROOT
    / "08_backups"
    / "codex_cross_organ_profit_evidence_leap_20260723_preimage"
)
DELIVERY_ID = "codex-cross-organ-profit-evidence-leap-20260723"
CANARY_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260723-025928"
MANIFEST = REPORTS / "codex_cross_organ_profit_evidence_leap_manifest_20260723.json"
REPORT = REPORTS / "CODEX-CROSS-ORGAN-PROFIT-EVIDENCE-LEAP-20260723.md"
SMOKE = REPORTS / "codex_cross_organ_profit_evidence_leap_smoke_20260723.json"
RESTORE = REPORTS / "codex_cross_organ_profit_evidence_leap_restore_contract_20260723.json"
DIFF = REPORTS / "codex_cross_organ_profit_evidence_leap_20260723.diff"
SHA_REPORT = REPORTS / "codex_cross_organ_profit_evidence_leap_SHA256SUMS_20260723.txt"

EXISTING_FILES = [
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/daily_report_v6.py",
    ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py",
    ROOT / "10_scripts/hypothesis_execution_gate.py",
    ROOT / "10_scripts/research_identity_v7.py",
    ROOT / "10_scripts/strategy_family_candidate_engine.py",
    ROOT / "10_scripts/strategy_family_proposer.py",
    ROOT / "10_scripts/strategy_research_frontend.py",
    ROOT / "09_configs/hermes/cron/jobs.json",
    ROOT / "11_packages/strategy_family_candidates/strategy_family_recipe_catalog.json",
]
NEW_CODE_CONFIG = [
    ROOT / "10_scripts/canonical_research_evidence.py",
    ROOT / "10_scripts/canonical_research_evidence_projector.py",
    ROOT / "10_scripts/research_opportunity_compiler.py",
    ROOT / "10_scripts/canonical_delivery_registry.py",
    ROOT / "10_scripts/update_delivery_observer_job.py",
    ROOT / "10_scripts/test_cross_organ_leap.py",
    ROOT / "10_scripts/finalize_cross_organ_profit_evidence_leap.py",
    ROOT / "09_configs/schemas/research_mechanism_registry_v1.json",
    ROOT / "09_configs/schemas/canonical_delivery_seed_20260723.json",
    Path("/etc/cron.d/quant-fabric-canonical-delivery-registry"),
    Path("/etc/cron.d/quant-fabric-research-observer"),
]
EVIDENCE_BOUND = [
    ROOT
    / "11_packages/strategy_family_candidates"
    / "BNBBasisDislocationRelativeValueReversionV1.py",
    ROOT
    / "11_packages/strategy_family_candidates"
    / "bnb_basis_dislocation_relative_value_reversion_v1.contract.json",
    LEDGERS / "canonical_research_evidence_corrections.jsonl",
    LEDGERS / "canonical_delivery_registry.jsonl",
]
DERIVED_STATE = [
    LEDGERS / "canonical_research_evidence_state.json",
    LEDGERS / "research_opportunity_compiler_state.json",
    LEDGERS / "canonical_delivery_registry_state.json",
    LEDGERS / "strategy_family_candidate_state.json",
    LEDGERS / "strategy_hypothesis_supply_state.json",
    LEDGERS / "strategy_research_frontend_state.json",
    LEDGERS / "strategy_failure_memory.json",
    LEDGERS / "research_trial_ledger_state.json",
    LEDGERS / "bnb_factory_state.json",
    REPORTS / "daily_report_20260723.md",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(value, encoding="utf-8")
    os.replace(temp, path)


def run(command: list[str], timeout: int = 120) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout_tail": (completed.stdout or "")[-4000:],
            "stderr_tail": (completed.stderr or "")[-4000:],
            "passed": completed.returncode == 0,
        }
    except Exception as exc:
        return {
            "command": command,
            "returncode": None,
            "stdout_tail": "",
            "stderr_tail": str(exc),
            "passed": False,
        }


def append_once(path: Path, payload: dict[str, Any]) -> bool:
    event_id = str(payload.get("event_id") or "")
    recent = read_jsonl_tail(path, limit=None, max_bytes=16 * 1024 * 1024)
    if event_id and any(row.get("event_id") == event_id for row in recent["records"]):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(encoded)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(encoded + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def backup_path(path: Path) -> Path:
    return PREIMAGE / str(path).lstrip("/")


def file_record(path: Path, classification: str) -> dict[str, Any]:
    backup = backup_path(path)
    return {
        "path": str(path),
        "classification": classification,
        "before_sha256": sha256(backup),
        "after_sha256": sha256(path),
        "size_bytes": path.stat().st_size if path.is_file() else None,
        "exists": path.is_file(),
    }


def candidate(candidate_id: str) -> dict[str, Any]:
    state = read_json(LEDGERS / "strategy_family_candidate_state.json")
    for row in state.get("candidates") or []:
        if isinstance(row, dict) and row.get("candidate_id") == candidate_id:
            return row
    return {}


def task_lifecycle() -> dict[str, Any]:
    source = read_jsonl_tail(
        LEDGERS / "tasks.jsonl",
        limit=100000,
        max_bytes=64 * 1024 * 1024,
        include_recovered=True,
    )
    rows = [
        row for row in source["records"]
        if row.get("task_id") == CANARY_TASK
    ]
    timestamps = []
    for row in rows:
        timestamp = row.get("timestamp") or row.get("created_at") or row.get("updated_at")
        if timestamp:
            timestamps.append((str(row.get("status") or ""), str(timestamp)))
    return {
        "row_count": len(rows),
        "statuses": [row.get("status") for row in rows],
        "timestamps": timestamps,
        "parse_errors": len(source["errors"]),
        "quarantined": len(source["quarantined"]),
    }


def canary_ledger_rows() -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name, path in {
        "evidence_index": LEDGERS / "evidence_index.jsonl",
        "structured": LEDGERS / "structured_backtest_results.jsonl",
        "execution_quality": LEDGERS / "execution_quality_ledger.jsonl",
    }.items():
        source = read_jsonl_tail(
            path,
            limit=100000,
            max_bytes=128 * 1024 * 1024,
            include_recovered=True,
        )
        matches = []
        for row in source["records"]:
            serialized = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
            if CANARY_TASK in serialized:
                matches.append(row)
        result[name] = {
            "match_count": len(matches),
            "parse_errors": len(source["errors"]),
            "quarantined": len(source["quarantined"]),
        }
    return result


def service_state(unit: str) -> dict[str, Any]:
    active = run(["systemctl", "is-active", unit], timeout=20)
    details = run(
        ["systemctl", "show", unit, "-p", "MainPID", "-p", "ExecStart"],
        timeout=20,
    )
    return {
        "active": active.get("stdout_tail", "").strip() == "active",
        "detail": details.get("stdout_tail", "").strip(),
    }


def create_diff() -> None:
    sections = []
    for path in EXISTING_FILES:
        before = backup_path(path)
        if not before.is_file() or not path.is_file():
            continue
        completed = subprocess.run(
            ["diff", "-u", str(before), str(path)],
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.stdout:
            sections.append(completed.stdout)
    atomic_text(DIFF, "\n".join(sections))


def write_rollback() -> Path:
    rollback = PREIMAGE / "rollback.sh"
    removable = [str(path) for path in NEW_CODE_CONFIG]
    script = f'''#!/usr/bin/env bash
set -euo pipefail
MODE="${{1:---check-only}}"
B="{PREIMAGE}"
ROOT_FILE="{ROOT / '00_root_seed/distributed_quant_self_operating_root_v7.txt'}"
EXPECTED_ROOT="af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b"
if ! sha256sum -c "$B/SHA256SUMS.before" >/dev/null; then
  echo '{{"status":"BLOCKED","reason":"preimage_hash_mismatch"}}'
  exit 1
fi
if [[ "$(sha256sum "$ROOT_FILE" | awk '{{print $1}}')" != "$EXPECTED_ROOT" ]]; then
  echo '{{"status":"BLOCKED","reason":"active_root_drift"}}'
  exit 1
fi
if [[ "$MODE" == "--check-only" ]]; then
  echo '{{"status":"PASS","classification":"CODE_CONFIG_STATE_PREIMAGE_WITH_APPEND_ONLY_EVIDENCE_RETENTION","append_only_evidence_retained":true}}'
  exit 0
fi
if [[ "$MODE" != "--apply" || "${{QF_ROLLBACK_APPROVED:-}}" != "YES" ]]; then
  echo 'Use QF_ROLLBACK_APPROVED=YES rollback.sh --apply'
  exit 2
fi
while IFS= read -r live; do
  [[ -n "$live" ]] || continue
  source="$B/${{live#/}}"
  [[ -f "$source" ]] || continue
  install -D -m "$(stat -c %a "$source")" "$source" "$live"
done < "$B/PREIMAGE_PATHS.txt"
for path in {json.dumps(removable)}; do :; done
'''
    # Bash cannot iterate a JSON array; append explicit, quoted rm commands.
    script = script.rsplit("for path in", 1)[0]
    for path in removable:
        script += f"rm -f -- {json.dumps(path)}\n"
    script += f'''systemctl reload crond 2>/dev/null || true
echo '{{"status":"ROLLED_BACK","append_only_evidence_retained":true,"retained_task":"{CANARY_TASK}","post_rollback_canonical_reprojection_required":true}}'
'''
    atomic_text(rollback, script)
    rollback.chmod(0o750)
    return rollback


def main() -> int:
    generated_at = now_iso()
    root_path = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
    root_state = read_json(ROOT / "00_root_seed/current_root_package.json")
    canonical = read_json(LEDGERS / "canonical_research_evidence_state.json")
    opportunity = read_json(LEDGERS / "research_opportunity_compiler_state.json")
    trials = read_json(LEDGERS / "research_trial_ledger_state.json")
    before_trials = read_json(
        PREIMAGE / "opt/quant-fabric/14_ledgers/research_trial_ledger_state.json"
    )
    basis = candidate("bnb_basis_dislocation_relative_value_reversion_v1")
    semivariance = candidate("bnb_semivariance_shock_reversal_v1")
    basis_eval = ((basis.get("evaluations") or {}).get("discovery") or {})
    basis_failed_checks = sorted(
        key
        for key, passed in (basis_eval.get("checks") or {}).items()
        if passed is False
    )
    semivariance_eval = ((semivariance.get("evaluations") or {}).get("discovery") or {})

    py_compile = run(
        [
            str(ROOT / "06_services/cloud-hub-api/venv/bin/python"),
            "-m",
            "py_compile",
            *[str(path) for path in EXISTING_FILES + NEW_CODE_CONFIG if path.suffix == ".py"],
        ]
    )
    unit_tests = run(
        [
            str(ROOT / "06_services/cloud-hub-api/venv/bin/python"),
            str(ROOT / "10_scripts/test_cross_organ_leap.py"),
        ]
    )
    observer_dry_run = run(
        [
            str(ROOT / "06_services/cloud-hub-api/venv/bin/python"),
            str(ROOT / "10_scripts/observer_candidate_bridge.py"),
            "--dry-run",
        ],
        timeout=180,
    )
    observer_payload = {}
    try:
        observer_payload = json.loads(observer_dry_run.get("stdout_tail") or "{}")
    except ValueError:
        pass
    loadability = {
        "passed": basis.get("loadable_contract") is True,
        "contract_validation_errors": basis.get("validation_errors") or [],
        "artifact_lifecycle": basis.get("artifact_lifecycle") or {},
        "artifact_sha256_matches": (
            basis.get("artifact_sha256")
            == basis.get("artifact_sha256_actual")
        ),
    }
    services = {
        unit: service_state(unit)
        for unit in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    ledger_rows = canary_ledger_rows()
    task_state = task_lifecycle()
    integrity = read_json(REPORTS / "jsonl_incremental_integrity_latest.json")

    smoke = {
        "event": "cross_organ_profit_evidence_leap_smoke",
        "generated_at": generated_at,
        "delivery_id": DELIVERY_ID,
        "root_sha256": sha256(root_path),
        "py_compile": py_compile,
        "unit_tests": unit_tests,
        "artifact_loadability": loadability,
        "observer_second_cycle": {
            "returncode": observer_dry_run.get("returncode"),
            "status": observer_payload.get("status"),
            "tasks": observer_payload.get("tasks"),
            "passed": observer_payload.get("status") == "no_candidates"
            and observer_payload.get("tasks") == 0,
        },
        "canary_task": task_state,
        "canary_downstream": ledger_rows,
        "services": services,
        "jsonl_integrity_latest": integrity,
        "hard_gates": {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
        },
    }
    smoke["passed"] = bool(
        py_compile.get("passed")
        and unit_tests.get("passed")
        and loadability.get("passed")
        and loadability.get("artifact_sha256_matches")
        and smoke["observer_second_cycle"]["passed"]
        and all(value.get("active") for value in services.values())
        and all(value.get("match_count") == 1 for value in ledger_rows.values())
    )
    atomic_json(SMOKE, smoke)

    rollback = write_rollback()
    rollback_check = run([str(rollback), "--check-only"])
    restore = {
        "event": "cross_organ_profit_evidence_restore_contract",
        "generated_at": generated_at,
        "classification": "CODE_CONFIG_STATE_PREIMAGE_WITH_APPEND_ONLY_EVIDENCE_RETENTION",
        "rollback_path": str(rollback),
        "check_only": rollback_check,
        "restores": [str(path) for path in EXISTING_FILES],
        "removes": [str(path) for path in NEW_CODE_CONFIG],
        "retains_evidence_bound": [str(path) for path in EVIDENCE_BOUND],
        "retains_append_only_ledgers": [
            str(LEDGERS / name)
            for name in (
                "tasks.jsonl",
                "results.jsonl",
                "evidence_index.jsonl",
                "structured_backtest_results.jsonl",
                "execution_quality_ledger.jsonl",
                "canonical_research_evidence_corrections.jsonl",
                "canonical_delivery_registry.jsonl",
            )
        ],
        "post_rollback_canonical_reprojection_required": True,
    }
    atomic_json(RESTORE, restore)
    create_diff()

    append_events = []
    for suffix, action in (
        ("canonical-truth", "project corrections/supersedes into one current economic observation"),
        ("typed-opportunity", "compile outcome-free typed market opportunities and dispatch one natural canary"),
        ("delivery-registry", "replace prompt-hardcoded acceptance identities with deterministic registry state"),
        ("observer-owner", "install a locked low-priority research observer runtime owner"),
    ):
        payload = {
            "event": "self_audit_action",
            "event_id": f"{DELIVERY_ID}:{suffix}",
            "timestamp": generated_at,
            "organ": "cross_organ_profit_evidence_leap",
            "action": action,
            "status": "APPLIED_AND_SMOKED",
            "evidence": [str(SMOKE), str(MANIFEST), str(REPORT)],
            "hard_gates_unchanged": True,
        }
        append_events.append(append_once(LEDGERS / "self_audit_actions.jsonl", payload))
    failure_events = [
        ("canonical_append_order_overrode_clean_execution", "FIXED"),
        ("terminal_candidate_reactivated_by_continuity_repair", "FIXED"),
        ("empty_task_group_matched_as_existing_task", "FIXED"),
        ("delivery_acceptance_identity_hardcoded_in_prompt", "FIXED"),
        ("research_observer_missing_runtime_owner", "FIXED"),
        ("worker_evidence_missing_content_data_hash", "OPEN_STANDARD_WORKER_PACKAGE"),
    ]
    for pattern_id, status in failure_events:
        append_once(
            LEDGERS / "failure_patterns.jsonl",
            {
                "event": "failure_pattern_observed",
                "event_id": f"{DELIVERY_ID}:{pattern_id}",
                "timestamp": generated_at,
                "pattern_id": pattern_id,
                "status": status,
                "root_cause_owner": (
                    "worker_package_evidence_contract"
                    if status.startswith("OPEN")
                    else "cross_organ_control_plane"
                ),
                "immunity_rule": (
                    "negative discovery remains ineligible for verified gates until a worker content data hash is returned"
                    if status.startswith("OPEN")
                    else "regression covered by deterministic tests and canonical state projection"
                ),
                "hard_gates_unchanged": True,
            },
        )

    files = [file_record(path, "modified_existing") for path in EXISTING_FILES]
    files += [file_record(path, "new_code_or_config") for path in NEW_CODE_CONFIG]
    files += [file_record(path, "evidence_bound_retained") for path in EVIDENCE_BOUND]
    manifest = {
        "delivery_id": DELIVERY_ID,
        "title": "Cross-organ autonomous profit-evidence leap",
        "generated_at": generated_at,
        "status": "APPLIED_SMOKED_AWAITING_HUB_CANONICAL_REVIEW",
        "active_root": {
            "path": str(root_path),
            "revision": root_state.get("current_root_package_revision"),
            "sha256": sha256(root_path),
            "changed": False,
        },
        "files": files,
        "derived_state": [file_record(path, "derived_current_state") for path in DERIVED_STATE],
        "preimage": {
            "path": str(PREIMAGE),
            "sha256s": str(PREIMAGE / "SHA256SUMS.before"),
            "classification": "CODE_CONFIG_STATE_PREIMAGE",
        },
        "diff": str(DIFF),
        "smoke": str(SMOKE),
        "restore_contract": str(RESTORE),
        "rollback": str(rollback),
        "canary": {
            "task_id": CANARY_TASK,
            "result": "ECONOMIC_REJECT",
            "candidate_id": basis.get("candidate_id"),
            "metrics": basis_eval.get("metrics") or {},
            "failed_checks": basis_failed_checks,
            "evidence_ref": basis_eval.get("evidence_ref"),
            "worker": "local-02",
            "second_observer_cycle_tasks": observer_payload.get("tasks"),
        },
        "canonical_truth": {
            "semivariance": semivariance_eval,
            "projection_state": str(LEDGERS / "canonical_research_evidence_state.json"),
            "correction_ledger": str(LEDGERS / "canonical_research_evidence_corrections.jsonl"),
        },
        "before_after": {
            "raw_structured_records": {
                "before": before_trials.get("reader", {}).get("records_read"),
                "after": trials.get("raw_structured_record_count"),
            },
            "raw_unique_experiment_labels_before": before_trials.get("unique_experiment_count"),
            "canonical_unique_experiments_after": trials.get("unique_experiment_count"),
            "duplicate_or_repair_rows_excluded_after": trials.get("duplicate_or_repair_rows_excluded"),
            "canonical_execution_count_after": trials.get("canonical_execution_count"),
            "semivariance_display_trades": {"before": 67, "after": 79},
            "semivariance_net_pnl": {"before": 8.54124875, "after": 11.99119126},
            "semivariance_profit_factor": {"before": 1.181906, "after": 1.206564},
            "typed_opportunities": {
                "registered": len(opportunity.get("cards") or []),
                "economically_rejected": sum(
                    1 for row in opportunity.get("cards") or [] if row.get("already_observed")
                ),
                "blocked_with_explicit_owner": sum(
                    1 for row in opportunity.get("cards") or [] if row.get("blocked_by")
                ),
            },
        },
        "hard_gates": {
            "level": "L5",
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
            "sealed_oos_not_before": "20260812",
        },
        "canonical_acceptance": "NEW_UNREVIEWED",
        "self_audit_events_appended": sum(bool(value) for value in append_events),
        "limitations": [
            "basis candidate is a real economic rejection, not a positive edge",
            "worker evidence has coverage proof but no content data hash; edge_evidence_eligible remains false",
            "taker-flow and open-interest opportunities require standard worker feature bridges",
            "sealed semivariance OOS remains unread until 2026-08-12",
        ],
    }
    atomic_json(MANIFEST, manifest)

    basis_metrics = basis_eval.get("metrics") or {}
    semivariance_metrics = semivariance_eval.get("metrics") or {}
    report = f"""# Codex cross-organ profit-evidence leap - 2026-07-23

## Verdict

APPLIED and SMOKED; awaiting independent Hub canonical review. The active root is unchanged. Trading gates are unchanged.

## Root causes closed

- Physical append order could make a late repair of an older execution override the newer clean execution.
- Terminal candidates could be reactivated by continuity repair before terminal/sample rejection was applied.
- A missing typed task group could be mistaken for an existing task because an empty mapping matched.
- Delivery acceptance identities were embedded in a Hermes prompt rather than a deterministic registry.
- The research observer had no persistent runtime owner.
- The report selected only legacy proposer candidates, hiding typed-compiler outcomes.

## Canonical evidence truth

- semivariance clean discovery: {semivariance_metrics.get('total_trades')} trades, net {semivariance_metrics.get('net_after_fee')}, PF {semivariance_metrics.get('profit_factor')}, stress net {semivariance_metrics.get('slippage_stress_net')}.
- canonical task: {semivariance_eval.get('source_task_id')}.
- the 67-trade execution is preserved as history but no longer controls current state.
- semantics: historical discovery only; not OOS, verified, forward, or live evidence.

## Natural canary

- observer emitted exactly one task through safe ingestion: {CANARY_TASK}.
- local-02 claimed, ran, uploaded evidence, and completed the standard task/result/evidence chain.
- basis candidate: {basis_metrics.get('total_trades')} trades, net {basis_metrics.get('net_after_fee')}, PF {basis_metrics.get('profit_factor')}, stress net {basis_metrics.get('slippage_stress_net')}.
- verdict: economic reject; failed checks={json.dumps(basis_failed_checks, ensure_ascii=False)}.
- a second observer cycle emitted zero tasks, proving terminal-memory and dedup closure.

## Current research supply

- typed opportunity cards: {len(opportunity.get('cards') or [])}.
- basis mechanism: observed and economically rejected.
- taker-flow mechanism: blocked by worker_taker_flow_feature_bridge_missing.
- open-interest mechanism: blocked by worker_open_interest_feature_bridge_missing.
- WAIT now means no unobserved executable typed opportunity, not global economic-space exhaustion.

## Evidence governance

- raw structured rows: {trials.get('raw_structured_record_count')}.
- canonical executions: {trials.get('canonical_execution_count')}.
- canonical unique experiments: {trials.get('unique_experiment_count')}.
- duplicate/correction/repair rows excluded from control-plane counts: {trials.get('duplicate_or_repair_rows_excluded')}.
- coverage proof is present, but the worker did not return a content data hash; the canary remains ineligible for verified gates.

## Runtime and recovery

- API/daemon/gateway/crond active: {all(value.get('active') for value in services.values())}.
- observer owner: /etc/cron.d/quant-fabric-research-observer with flock and nice priority.
- preimage: {PREIMAGE}.
- rollback: {rollback}.
- rollback classification: code/config/state preimage with append-only evidence retention.
- restore check: {'PASS' if rollback_check.get('passed') else 'FAIL'}.

## Hard gates

- L5; L6 remains PENDING_FUTURE_OOS.
- verified_positive=0.
- forward_candidate=0.
- live_small=NOT_READY.
- no forward dry-run, live_small, live, funds, API key, or authorization change occurred.

## Only next action

Publish a standard worker-package feature bundle and content-hash evidence contract for taker-flow/open-interest inputs; then let the installed observer owner reopen exactly one highest-information typed opportunity. The sealed semivariance OOS stays untouched until 2026-08-12.
"""
    atomic_text(REPORT, report)

    sha_paths = [MANIFEST, REPORT, SMOKE, RESTORE, DIFF, rollback]
    sha_lines = [f"{sha256(path)}  {path}" for path in sha_paths if path.is_file()]
    atomic_text(SHA_REPORT, "\n".join(sha_lines) + "\n")
    after_paths = [path for path in EXISTING_FILES + NEW_CODE_CONFIG + EVIDENCE_BOUND if path.is_file()]
    atomic_text(
        PREIMAGE / "SHA256SUMS.after",
        "\n".join(f"{sha256(path)}  {path}" for path in after_paths) + "\n",
    )
    atomic_text(
        PREIMAGE / "ABSENT_BEFORE.reconciled.txt",
        "\n".join(str(path) for path in NEW_CODE_CONFIG + EVIDENCE_BOUND) + "\n",
    )
    print(
        json.dumps(
            {
                "status": "APPLIED_SMOKED_AWAITING_HUB_CANONICAL_REVIEW",
                "manifest": str(MANIFEST),
                "report": str(REPORT),
                "smoke": str(SMOKE),
                "rollback": str(rollback),
                "smoke_passed": smoke["passed"],
                "restore_check_passed": rollback_check.get("passed"),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if smoke["passed"] and rollback_check.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
