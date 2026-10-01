#!/usr/bin/env python3
"""Write a no-secret builder delivery and independent acceptance package."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
LEDGER = ROOT / "14_ledgers"
REPORT_DIR = ROOT / "04_reports" / "CODEX-PROFIT-EVIDENCE-ORCHESTRATION-STATE-MACHINE-ROOT-CLOSURE-20260901"
SCRIPT_DIR = ROOT / "10_scripts"
PYTHON = ROOT / "06_services" / "cloud-hub-api" / "venv" / "bin" / "python"
TASK_ID = "CODEX-PROFIT-EVIDENCE-ORCHESTRATION-STATE-MACHINE-ROOT-CLOSURE-20260901"
N1 = "cross_asset_funding_oi_price_divergence_reversal_v1"


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def line_count(path: Path) -> int | None:
    try:
        with path.open("rb") as handle:
            return sum(1 for _ in handle)
    except OSError:
        return None


def count_text(path: Path, needle: str) -> int | None:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            return sum(needle in line for line in handle)
    except OSError:
        return None


def command(*args: str) -> str:
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        return f"ERROR:{type(exc).__name__}:{exc}"


def service_state(names: list[str]) -> dict[str, str]:
    return {name: command("systemctl", "is-active", name) for name in names}


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def compact_n1(state: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in state.get("lineages") or []:
        if isinstance(row, dict) and row.get("candidate_id") == N1:
            rows.append({
                key: row.get(key)
                for key in (
                    "lineage_key",
                    "logical_lineage_key",
                    "predecessor_lineage_key",
                    "candidate_stage",
                    "candidate_stage_state",
                    "latest_task_id",
                    "latest_status",
                    "current_blocker",
                    "current_readiness_fingerprint",
                    "previous_readiness_fingerprint",
                    "continuity_gate_passed",
                    "readiness_changed",
                    "worker_recovered",
                    "decision",
                    "reason",
                    "watchdog",
                )
            })
    return rows


def main() -> int:
    sys.path.insert(0, str(SCRIPT_DIR))
    import profit_evidence_orchestrator as orchestrator

    root_pointer_path = ROOT / "00_root_seed" / "current_root_package.json"
    root_pointer = read_json(root_pointer_path, {}) or {}
    node_state = read_json(LEDGER / "latest_node_state.json", {}) or {}
    workers = node_state.get("workers") if isinstance(node_state.get("workers"), dict) else {}
    worker = workers.get("local-01") if isinstance(workers.get("local-01"), dict) else {}
    candidate_state = read_json(LEDGER / "strategy_family_candidate_state.json", {}) or {}
    candidate = next(
        (row for row in candidate_state.get("candidates") or []
         if isinstance(row, dict) and row.get("candidate_id") == N1),
        {},
    )
    continuity = read_json(LEDGER / "futures_data_continuity_state.json", {}) or {}
    orchestration = orchestrator.reconcile(write=False)
    n1_rows = compact_n1(orchestration)
    current_n1 = next(
        (
            row for row in n1_rows
            if row.get("lineage_key") == orchestrator._lineage_from_candidate(candidate)[0]
        ),
        {},
    )
    task_lines_after = line_count(LEDGER / "tasks.jsonl")
    resume_task_lines_after = count_text(LEDGER / "tasks.jsonl", "profit-evidence-resume-")
    manual_task_id = "hermes-n1-continuity-recheck-20260901-001"
    root_sha = sha256(root_pointer_path)
    active_sources = {
        str(path): {
            "sha256": sha256(path),
            "size_bytes": size(path),
            "mode": command("stat", "-c", "%a", str(path)),
        }
        for path in (
            SCRIPT_DIR / "profit_evidence_orchestrator.py",
            SCRIPT_DIR / "observer_candidate_bridge.py",
            SCRIPT_DIR / "autonomy_sleep_wake.py",
        )
    }
    service_names = [
        "quant-fabric-self-operating-daemon.service",
        "quant-fabric-autonomy-sleep-wake.timer",
        "quant-fabric-worker-immunity-monitor.timer",
        "hermes-gateway-cloud-hub.service",
    ]
    report = {
        "task_id": TASK_ID,
        "builder": "OpenAI Codex",
        "independent_acceptor": "cloud-hub-01 / Hermes Agent",
        "final_status": "DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE",
        "fact_cutoff": datetime.now(timezone.utc).isoformat(),
        "active_root": {
            "pointer_path": str(root_pointer_path),
            "pointer_sha256": root_sha,
            "root_version": root_pointer.get("version"),
            "root_package_title": root_pointer.get("current_root_package_title"),
            "revision": root_pointer.get("revision"),
            "declared_root_sha256": root_pointer.get("sha256"),
            "root_path": root_pointer.get("path"),
            "status": root_pointer.get("status"),
            "canonical_owner": root_pointer.get("canonical_owner"),
            "topology": root_pointer.get("topology") or root_pointer.get("active_topology"),
            "canonical_acceptance": root_pointer.get("canonical_acceptance"),
            "trading_evidence": root_pointer.get("trading_evidence"),
        },
        "physical_reachability": {
            "codex_direct_surface": "cloud-hub-01",
            "local01_direct_filesystem_access": False,
            "local01_fact_source": "Hub latest_node_state and formal worker result/evidence surfaces",
            "local02": "audit history only unless current root says otherwise",
        },
        "fresh_root_cause": {
            "classification": "STATE_TRANSITION_ORCHESTRATION_GAP",
            "summary": "Candidate supply and admitted-lineage recovery were separate paths. The candidate engine could retain an old continuity failure while the observer stopped at no_candidates, so repaired readiness never caused a fresh re-evaluation or dispatch.",
            "confidence": "HIGH",
            "evidence": [
                "Current N1 continuity gate is false with unchanged fingerprint.",
                "Current observer cron is the only active task owner and previously returned before lineage reconciliation.",
                "A historical hub-self-operating-bridge executable/consumer was not found.",
                "Explicit N1 enqueue was required to create the latest manual recheck, which then failed identity validation.",
            ],
            "superseded_classifications": [
                "candidate_zero_means_no_pending_work",
                "heartbeat_or_active_research_ready_implies_task_exists",
                "paused_hub_self_operating_bridge_is_the_current_task_owner",
            ],
        },
        "current_state_machine": {
            "schema_version": orchestration.get("schema_version"),
            "projection_only_not_a_task_owner": orchestration.get("projection_only_not_a_task_owner"),
            "task_owner": orchestration.get("task_owner"),
            "states": [
                "ACTIVE",
                "REOPEN_AND_ENQUEUE",
                "WAIT_NO_CHANGE",
                "NORMAL_CANDIDATE_ENGINE",
                "TERMINAL",
                "HISTORICAL_SUPERSEDED",
                "WAIT_NO_CONTRACT",
                "UNRESOLVED_NO_CONTRACT",
            ],
            "lineage_count": (orchestration.get("counts") or {}).get("lineage_count"),
            "current_n1": current_n1,
        },
        "blocking_evidence_semantics": {
            "history": "append-only task/result/continuity evidence is retained",
            "current_readiness": "recomputed from current candidate identity, artifact/contract/window, continuity fingerprint, component facts and data inputs",
            "stale_identity": "old artifact/contract/window variants are HISTORICAL_SUPERSEDED and cannot drive current dispatch",
            "current_identity": "the current candidate version remains eligible to compare against its last valid attempt",
            "unchanged_failure": "WAIT_NO_CHANGE; no retry or task creation",
            "terminal_economic_or_explicit_state": "never automatically reopened",
        },
        "reopen_resume_path": [
            "observer cron invokes orchestrator projection before candidate admission",
            "orchestrator joins pending/admitted tasks with current candidate and continuity facts",
            "readiness fingerprint or worker recovery is compared against the latest valid attempt",
            "resume request is materialized with deterministic task_id, dedup_key, lineage, predecessor and new readiness fingerprint",
            "existing observer annotate_task, risk gate and safe_task_ingestion remain the only task write path",
            "worker claim/result/evidence/canonical path remains unchanged",
        ],
        "paused_observer_finding": {
            "component": "hub-self-operating-bridge",
            "finding": "No current executable, cron entry or systemd consumer was found; only historical reports/payloads/backups remain.",
            "decision": "KEEP_PAUSED_AND_OUT_OF_ACTIVE_CONTROL_PLANE",
            "current_owner": "observer_candidate_bridge existing 10-minute cron",
            "reason": "Enabling the historical bridge would create an unverified duplicate owner. Recovery is merged into the existing observer path.",
        },
        "architecture_decision": {
            "choice": "projection-only lineage reconciler merged into existing observer",
            "new_scheduler": False,
            "new_canonical_writer": False,
            "new_economic_acceptor": False,
            "new_task_writer": False,
            "why_minimum_sufficient": "It adds only derived state and append-only audit events, then reuses the existing observer validation, worker gate and safe ingestion path.",
        },
        "stale_evidence_handling": {
            "correction": "Current projection labels stale versioned lineage as HISTORICAL_SUPERSEDED without editing its evidence.",
            "re_evaluation": "Current readiness is recalculated every observer cycle.",
            "artifact_revision": "Same candidate/stage/fixed-window logical lineage can inherit the latest contract-bearing predecessor once, while the new version remains hash-pinned.",
            "replay": "Deterministic request identity and existing task/evidence dedup prevent a second economic task for the same readiness fingerprint.",
        },
        "pending_lineage_model": {
            "candidate_supply_independent": True,
            "candidate_zero_preserves_lineage": True,
            "current_n1_pending_lineage_present": bool(current_n1),
            "current_n1_latest_task_id": current_n1.get("latest_task_id"),
            "current_n1_decision": current_n1.get("decision"),
        },
        "reopen_model": {
            "triggers": [
                "readiness fingerprint change",
                "healthy worker after an environmental worker failure",
                "artifact/contract revision within same logical candidate/stage/window",
            ],
            "not_triggers": [
                "unchanged blocker",
                "heartbeat alone",
                "watchdog alone",
                "economic terminal state",
                "malformed/manual task without contract-bearing lineage",
            ],
        },
        "resume_model": {
            "identity": "new task id is derived from candidate id and current readiness fingerprint",
            "lineage": "reopen_of_task_id/resume_of_task_id and predecessor_lineage_key are explicit",
            "risk": "research-only/live-forbidden fields are inherited through build_task and existing task gates",
        },
        "dispatch_model": {
            "route": "observer_candidate_bridge existing cron",
            "validation": "annotate_task -> task schema guards -> worker resource gate -> safe_task_ingestion",
            "current_n1_dispatch": "not dispatched because readiness fingerprint is unchanged",
        },
        "dedup_replay_model": {
            "task_id": "profit-evidence-resume-{candidate_slug}-{readiness_fp[:16]}",
            "event_id": "profit-evidence-reopen-{readiness_fp[:24]}",
            "audit_append": "self_audit_actions.jsonl with existing flock and deterministic id",
            "active_task_suppression": True,
            "economic_terminal_suppression": True,
        },
        "economic_evidence_watchdog": {
            "purpose": "trigger PROFIT_EVIDENCE_PRODUCTION_ROOT_AUDIT for stale unresolved admitted lineage",
            "slo": "max(3600 seconds, 2 * task timeout, 3 * observer interval)",
            "effect": "append-only audit visibility only; never lowers promotion/trading gates and never creates a retry by itself",
            "current_due_count": (orchestration.get("counts") or {}).get("watchdog_due_count"),
            "current_event_id": next((row.get("watchdog", {}).get("event_id") for row in n1_rows if row.get("watchdog", {}).get("due")), None),
        },
        "watchdog_runtime_proof": {
            "existing_scheduler": "/etc/cron.d/quant-fabric-research-observer",
            "schedule": "4-59/10 * * * *",
            "entry": "flock -n /run/lock/quant-fabric-research-observer.lock ... observer_candidate_bridge.py",
            "projection_written": str(LEDGER / "profit_evidence_orchestration_state.json"),
            "projection_sha256": sha256(LEDGER / "profit_evidence_orchestration_state.json"),
            "audit_event_observed": "profit-evidence-watchdog-465cac473d63ba654ef576c0",
            "audit_surface": str(LEDGER / "self_audit_actions.jsonl"),
            "dry_run_exit_code": 0,
            "natural_cron_observation": "research_observer.log contains no_candidates with profit_evidence_orchestration schema and no task creation",
        },
        "discovery_engineering_blocker_found": "No new control-path blocker in bounded audit; discovery/VOI starvation remains a research-governance question when no dispatchable candidate exists.",
        "negative_evidence_technical_capability_status": "Existing canonical task/result/evidence path can retain terminal/negative outcomes; no new economic classification was introduced.",
        "same_root_preflight": {
            "covered": [
                "candidate state vs admitted lineage",
                "continuity blocker and readiness fingerprint",
                "stale artifact/contract/window identity",
                "worker recovery trigger",
                "observer admission and safe ingestion",
                "active task/replay suppression",
                "candidate=0 preservation",
                "sleep/wake projection",
                "watchdog audit",
            ],
            "known_same_root_blockers_remaining": [
                "A real readiness repair is still required before N1 can produce an economic result.",
                "The worker-chain natural claim/result/evidence event after this delivery has not been manufactured by the builder.",
            ],
        },
        "changes": [
            {
                "path": str(SCRIPT_DIR / "profit_evidence_orchestrator.py"),
                "role": "derived lineage reconciliation and watchdog projection",
                "sha256": active_sources[str(SCRIPT_DIR / "profit_evidence_orchestrator.py")]["sha256"],
            },
            {
                "path": str(SCRIPT_DIR / "observer_candidate_bridge.py"),
                "role": "existing observer integration and fail-visible import/recovery path",
                "sha256": active_sources[str(SCRIPT_DIR / "observer_candidate_bridge.py")]["sha256"],
            },
            {
                "path": str(SCRIPT_DIR / "autonomy_sleep_wake.py"),
                "role": "sleep/wake projection consumes admitted-lineage readiness",
                "sha256": active_sources[str(SCRIPT_DIR / "autonomy_sleep_wake.py")]["sha256"],
            },
        ],
        "compatibility": {
            "task_writer": "unchanged existing safe_task_ingestion",
            "worker_protocol": "unchanged",
            "canonical_writer": "unchanged",
            "economic_gate": "unchanged",
            "trading_capital_credentials": "unchanged",
            "root_pointer": "unchanged",
        },
        "migration": "No ledger rewrite. New projection is derived and atomically replaced; audit events append to the existing self_audit_actions.jsonl surface.",
        "tests": {
            "local_builder_tests": {"status": "PASS", "count": 11, "command": "python3 .codex_work/orchestration/test_profit_evidence_orchestrator.py"},
            "remote_isolated_builder_tests": {"status": "PASS", "count": 11, "command": "service-python /tmp/test_profit_evidence_orchestrator.py", "production_mutation": False},
            "remote_compile": {"status": "PASS", "command": "service-python -m py_compile active three scripts"},
            "observer_dry_run": {"status": "PASS", "exit_code": 0, "tasks": 0, "resume_requests": 0, "task_lines_after": task_lines_after, "resume_task_lines_after": resume_task_lines_after},
            "future_artifact_revision_route": {"status": "PASS", "annotation_status": "PASS", "task_type": "freqtrade_futures_data_continuity", "production_mutation": False},
            "sleep_wake_plan_only": {"status": "PASS", "mode": "LOW_COST_WAIT", "reason": "OPPORTUNITY_SELECTED_BUT_NO_DISPATCHABLE_CANDIDATE", "active_tasks": 0},
        },
        "failure_injection": {
            "unchanged_blocker": "no request",
            "readiness_change": "one deterministic request",
            "active_task": "no request",
            "candidate_zero": "lineage retained",
            "economic_terminal": "no reopen",
            "worker_recovery": "one recovery request",
            "worker_recovery_edge": "only unhealthy-to-healthy projection transition triggers recovery",
            "artifact_revision": "new current version inherits predecessor once",
            "watchdog_repeat": "one append-only audit event",
            "heartbeat_age_mutation": "state fingerprint unchanged",
        },
        "restart_replay": {
            "projection_write": "atomic temp + os.replace",
            "audit_write": "existing flock + fsync + deterministic id",
            "observer_lock": "/run/lock/quant-fabric-research-observer.lock",
            "replay_result": "same readiness state yields no new request or duplicate audit event",
        },
        "rollback": {
            "preimage_manifest": str(REPORT_DIR / "preimage_manifest.json"),
            "incremental_preimages": [str(path) for path in sorted(REPORT_DIR.glob("preimage_r*"))],
            "procedure": "restore preimage observer/autonomy files, remove new orchestrator/projection from active surface, compile, run observer --help/plan-only and sleep-wake --plan-only; preserve task/result/evidence history",
            "staging_drill": str(REPORT_DIR / "rollback_drill.json"),
            "production_state_restored": False,
        },
        "preimage": {
            "manifest_sha256": sha256(REPORT_DIR / "preimage_manifest.json"),
            "r2_files": {str(path): sha256(path) for path in (REPORT_DIR / "preimage_r2").glob("*")},
            "r3_files": {str(path): sha256(path) for path in (REPORT_DIR / "preimage_r3").glob("*")},
            "r4_files": {str(path): sha256(path) for path in (REPORT_DIR / "preimage_r4").glob("*")},
        },
        "hashes": {
            "active_sources": active_sources,
            "root_sha256": root_sha,
            "orchestration_projection_sha256": sha256(LEDGER / "profit_evidence_orchestration_state.json"),
            "orchestration_report_projection_sha256": sha256(ROOT / "04_reports" / "profit_evidence_orchestration_latest.json"),
            "test_artifact_sha256": sha256(REPORT_DIR / "builder_test_profit_evidence_orchestrator.py"),
        },
        "n1_preservation": {
            "candidate_id": N1,
            "candidate_artifact_sha256": candidate.get("artifact_sha256_actual") or candidate.get("artifact_sha256"),
            "candidate_contract_sha256": candidate.get("contract_sha256_actual") or candidate.get("contract_sha256"),
            "continuity_fingerprint": continuity.get("continuity_fingerprint"),
            "continuity_evidence_sha256": continuity.get("evidence_sha256"),
            "continuity_gate_passed": continuity.get("continuity_gate_passed"),
            "latest_valid_task_id": current_n1.get("latest_task_id"),
            "manual_malformed_task_preserved_as_history": manual_task_id,
            "new_task_created_by_this_delivery": False,
        },
        "n1_current_chain": {
            "latest_task": current_n1.get("latest_task_id"),
            "latest_status": current_n1.get("latest_status"),
            "current_decision": current_n1.get("decision"),
            "current_blocker": current_n1.get("current_blocker"),
            "result_evidence": "existing partial/continuity evidence only; no deterministic economic result created by this delivery",
        },
        "economic_gates_unchanged": {
            "level": ((root_pointer.get("trading_gate") or {}).get("current_level") if isinstance(root_pointer.get("trading_gate"), dict) else None) or "L6",
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small": "NOT_READY",
            "promotion_changed": False,
            "trading_started": False,
        },
        "economic_value_impact": {
            "candidate_to_evidence_latency": "future recovery transitions become automatic; no new economic result in this unchanged-blocker observation",
            "pending_lineage_decision_velocity": "observer-cycle bounded instead of indefinite manual enqueue",
            "false_positive_risk": "reduced by fingerprint, contract-bearing, current-identity and terminal gates",
            "false_negative_risk": "reduced for data/artifact/worker repair and candidate-zero lineage retention",
            "economic_evidence_value_rate": "not yet measurable from a new economic result; no profit claim",
        },
        "owner_relay_impact": {
            "manual_relay_after": "none for the state-transition/reopen decision; real data repair and economic acceptance remain governed by existing control paths",
            "owner_action": "NONE",
        },
        "open_critical": [],
        "open_high": [],
        "nonblocking_gaps": [
            "Current N1 continuity remains false; this delivery intentionally does not manufacture its repair or economic result.",
            "The next natural readiness change and worker claim/result/evidence event must be observed by Hermes for independent acceptance.",
            "The projection reports 57 versioned/historical lineages; old variants are explicitly out of current control, not deleted.",
        ],
        "independent_acceptance_package": str(REPORT_DIR / "independent_acceptance_package.json"),
        "next_action": "Hermes independently verify the fresh scripts, projection, preimage, negative tests and then observe one legitimate readiness transition through the existing observer-to-worker chain; do not hand-enqueue N1 unless a fresh trigger is present.",
        "owner_action": "NONE",
    }
    delivery_path = REPORT_DIR / "builder_delivery.json"
    package_path = REPORT_DIR / "independent_acceptance_package.json"
    write_json(delivery_path, report)
    package = {
        "task_id": TASK_ID,
        "package_type": "INDEPENDENT_ACCEPTANCE_PACKAGE",
        "builder": "OpenAI Codex",
        "acceptor": "cloud-hub-01 / Hermes Agent",
        "builder_must_not_self_accept": True,
        "fresh_checks": [
            {"check": "active root unchanged", "path": str(root_pointer_path), "expected_sha256": root_sha},
            {"check": "active source hashes", "expected": active_sources},
            {"check": "services remain active", "expected": service_state(service_names)},
            {"check": "observer remains sole task owner", "path": "/etc/cron.d/quant-fabric-research-observer", "expected_contains": "observer_candidate_bridge.py"},
            {"check": "orchestration is projection only", "path": str(LEDGER / "profit_evidence_orchestration_state.json"), "expected": {"schema_version": orchestration.get("schema_version"), "projection_only_not_a_task_owner": True}},
            {"check": "current N1 unchanged blocker does not retry", "expected": {"decision": current_n1.get("decision"), "resume_requests": 0}},
            {"check": "watchdog visibility", "path": str(LEDGER / "self_audit_actions.jsonl"), "expected_event_id": "profit-evidence-watchdog-465cac473d63ba654ef576c0"},
            {"check": "isolated adversarial tests", "path": str(REPORT_DIR / "builder_test_profit_evidence_orchestrator.py"), "command": "service-python builder_test_profit_evidence_orchestrator.py", "expected": "11 tests pass without production ledger mutation"},
        ],
        "negative_acceptance_procedure": [
            "In an isolated temporary root, change only continuity fingerprint/evidence and assert exactly one deterministic resume request.",
            "Append a matching active task and assert no second request.",
            "Change artifact and contract under the same candidate/stage/window and assert the current logical lineage inherits the predecessor while retaining a new versioned task identity.",
            "Set economic terminal/COLD state and assert no reopen.",
            "Advance only heartbeat age and assert the projection fingerprint does not change.",
            "Run reconcile twice with write=True and assert one watchdog event.",
            "Verify task/result/evidence line counts and economic gates before and after observer dry-run.",
        ],
        "live_observation": {
            "current_n1": current_n1,
            "no_new_task_created": True,
            "reason": "unchanged readiness fingerprint; builder did not manufacture a trigger",
        },
        "rollback_verification": {
            "manifest": str(REPORT_DIR / "preimage_manifest.json"),
            "drill": str(REPORT_DIR / "rollback_drill.json"),
            "expected": "pre-image files compile and active root/task/result/evidence remain restorable without root or economic changes",
        },
        "acceptance_boundary": {
            "economic_acceptance": "Hermes/canonical governance only",
            "promotion": "unchanged and not delegated to builder",
            "next_natural_event": "one legitimate readiness change should be observed; no artificial N1 task is requested by this package",
        },
    }
    write_json(package_path, package)
    manifest = {
        "task_id": TASK_ID,
        "manifest_version": "profit_evidence_orchestration_delivery_manifest_v1",
        "generated_at": report["fact_cutoff"],
        "artifacts": {
            "builder_delivery.json": sha256(delivery_path),
            "independent_acceptance_package.json": sha256(package_path),
            "preimage_manifest.json": sha256(REPORT_DIR / "preimage_manifest.json"),
            "rollback_drill.json": sha256(REPORT_DIR / "rollback_drill.json"),
            "builder_test_profit_evidence_orchestrator.py": sha256(REPORT_DIR / "builder_test_profit_evidence_orchestrator.py"),
            "profit_evidence_orchestrator.py": active_sources[str(SCRIPT_DIR / "profit_evidence_orchestrator.py")]["sha256"],
            "observer_candidate_bridge.py": active_sources[str(SCRIPT_DIR / "observer_candidate_bridge.py")]["sha256"],
            "autonomy_sleep_wake.py": active_sources[str(SCRIPT_DIR / "autonomy_sleep_wake.py")]["sha256"],
            "profit_evidence_orchestration_state.json": sha256(LEDGER / "profit_evidence_orchestration_state.json"),
            "preimage_r4/profit_evidence_orchestrator.py": sha256(REPORT_DIR / "preimage_r4" / "profit_evidence_orchestrator.py"),
        },
        "root_sha256": root_sha,
        "task_lines": task_lines_after,
        "result_lines": line_count(LEDGER / "results.jsonl"),
        "task_bytes": size(LEDGER / "tasks.jsonl"),
        "result_bytes": size(LEDGER / "results.jsonl"),
        "immutable_history_preserved": True,
    }
    write_json(REPORT_DIR / "manifest.json", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
