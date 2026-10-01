#!/usr/bin/env python3
"""Deterministic risk-aware low-cost sleep/wake projection for V8."""

import argparse
import fcntl
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
# Resolving the sibling directory makes the same code testable from an
# isolated rollback stage while resolving to this production directory in the
# normal service unit.
SCRIPTS = Path(__file__).resolve().parent
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
ORCHESTRATION_STATE = LEDGERS / "profit_evidence_orchestration_state.json"
ACTIVE_INTERVENTION_STATES = {
    "ADMIN_RECOVERY_REQUIRED",
    "BLOCKED",
    "PENDING_ADMIN_RECOVERY",
}
RETIREMENT_EVENTS = {
    "task_retired_l02_decommissioned",
    "task_retired",
    "task_retired_decommissioned",
}

sys.path.insert(0, str(SCRIPTS))

from jsonl_safe_reader import iter_jsonl_stream  # noqa: E402
from active_root_contract import load_active_root  # noqa: E402
from topology_policy import active_worker_nodes, load_topology, retired_worker_nodes  # noqa: E402
from worker_dispatch_gate import evaluate_worker_dispatch  # noqa: E402
from research_supply_starvation_detector import ACTIVE_TASK_STATES, assess_research_supply, write_projection  # noqa: E402
from binance_rate_limit_guard import run_safe_probe_recovery, safe_probe_recovery_status  # noqa: E402


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def sha256_file(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def atomic_write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def append_jsonl(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def current_tasks(root):
    path = Path(root) / "14_ledgers" / "tasks.jsonl"
    errors = []
    quarantined = []
    latest = {}
    retired_task_ids = set()
    for row in iter_jsonl_stream(path, errors=errors, quarantined=quarantined):
        task_id = str(row.get("task_id") or "").strip()
        if task_id:
            if str(row.get("event") or "") in RETIREMENT_EVENTS:
                retired_task_ids.add(task_id)
            latest[task_id] = row
    retired = set(retired_worker_nodes(root))
    active = [
        row for row in latest.values()
        if str(row.get("status") or "").lower() in ACTIVE_TASK_STATES
        and str(row.get("task_id") or "") not in retired_task_ids
        and str(row.get("target_node") or "") not in retired
    ]
    active.sort(key=lambda row: str(row.get("task_id") or ""))
    return {
        "active_count": len(active),
        "by_status": dict(sorted(Counter(
            str(row.get("status") or "unknown").lower() for row in active
        ).items())),
        "by_target": dict(sorted(Counter(
            str(row.get("target_node") or "unassigned") for row in active
        ).items())),
        "tasks": [
            {
                "task_id": row.get("task_id"),
                "task_type": row.get("task_type"),
                "status": row.get("status"),
                "target_node": row.get("target_node"),
            }
            for row in active
        ],
        "reader": {
            "parse_errors": len(errors),
            "quarantined_records": len(quarantined),
            "source": str(path),
        },
        "retired_target_count_excluded": sum(
            1
            for row in latest.values()
            if str(row.get("status") or "").lower() in ACTIVE_TASK_STATES
            and (
                str(row.get("task_id") or "") in retired_task_ids
                or str(row.get("target_node") or "") in retired
            )
        ),
        "retired_task_identity_count": len(retired_task_ids),
    }


def collect_not_before(value, found=None):
    found = found if found is not None else set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "not_before" and isinstance(item, str) and item:
                found.add(item)
            else:
                collect_not_before(item, found)
    elif isinstance(value, list):
        for item in value:
            collect_not_before(item, found)
    return sorted(found)


def root_identity(root):
    identity = load_active_root(Path(root))
    return {
        "version": identity["version"],
        "revision": identity["revision"],
        "path": identity["path"],
        "sha256": identity["sha256"],
        "pointer_sha256": identity["pointer_sha256"],
    }


def current_information_gain(root):
    """Read the V9 current research frontier, not an older compiler projection."""
    current = read_json(Path(root) / "04_reports" / "v81_information_gain_latest.json")
    wake = current.get("wake") if isinstance(current.get("wake"), dict) else {}
    return {
        "status": str(current.get("status") or ""),
        "reason": str(current.get("status") or ""),
        "wake": wake,
        "source": str(Path(root) / "04_reports" / "v81_information_gain_latest.json"),
    }


def runtime_condition(durable, gates):
    """Classify current runtime truth without reinterpreting advisory proof debt."""
    status = str(durable.get("status") or "").upper()
    blockers = [
        str(item)
        for gate in gates.values()
        for item in (gate.get("blockers") or [])
    ]
    if status == "BLOCKED_NODE_OFFLINE" or any(
        item in {"heartbeat_stale", "canonical_runtime_stale"} for item in blockers
    ):
        return "WORKER_UNREACHABLE"
    if status == "NODE_CREDENTIAL_MIGRATION_PENDING" or any(
        "mismatch" in item or "identity_conflict" in item for item in blockers
    ):
        return "IDENTITY_MISMATCH"
    if status == "BLOCKED_ADMIN_RECOVERY_REQUIRED":
        return "HUMAN_RECOVERY_REQUIRED"
    if status in {
        "SUPERVISOR_PROOF_PENDING",
        "UPDATE_RUNTIME_PROOF_PENDING",
        "LEASE_CONTINUITY_PROOF_PENDING",
    }:
        return "DURABLE_PROOF_PENDING"
    if status == "DURABLE_AUTONOMY_PROVEN":
        return "RUNTIME_HEALTHY"
    return "ENGINEERING_FAULT_OR_UNKNOWN"


def external_recovery_contract(root, gates, intervention):
    root = Path(root)
    request_path = root / "04_reports" / "worker_admin_recovery_request_v112346_20260730.json"
    request = read_json(request_path)
    command_by_node = request.get("commands") or {}
    bootstrap = request.get("bootstrap") or {}
    active = []
    nodes = intervention.get("nodes") or {}
    for node_id, gate in gates.items():
        state = nodes.get(node_id) or {}
        if (
            gate.get("decision") != "DEFER_EXTERNAL_BLOCKER"
            or state.get("status") not in ACTIVE_INTERVENTION_STATES
        ):
            continue
        active.append({
            "node_id": node_id,
            "status": state.get("status") or "EXTERNAL_RECOVERY_REQUIRED",
            "classification": state.get("classification"),
            "intervention_fingerprint": state.get("intervention_fingerprint"),
            "source_task_id": state.get("source_task_id"),
            "required_command": command_by_node.get(node_id),
            "bootstrap_url": bootstrap.get("url"),
            "bootstrap_sha256": bootstrap.get("sha256"),
            "gate_blockers": gate.get("blockers") or [],
        })
    return {
        "active": bool(active),
        "request_path": str(request_path),
        "request_sha256": sha256_file(request_path),
        "nodes": active,
        "automatic_retry_forbidden": bool(active),
    }


def evaluate_autonomy_state(root=ROOT, observed_at=None, gate_snapshots=None):
    root = Path(root)
    now = observed_at or datetime.now(timezone.utc)
    nodes = active_worker_nodes(root)
    risk_classes = (
        "OBSERVABILITY_READ_ONLY",
        "DATA_BACKFILL",
        "RECOVERY_SAFE",
        "PACKAGE_ATTESTATION",
        "RESEARCH_EXECUTION",
        "TRADING_PREFLIGHT",
        "LIVE_TRADING",
    )
    risk_gates = {
        node_id: {
            risk_class: evaluate_worker_dispatch(
                node_id,
                root=root,
                snapshots=gate_snapshots,
                observed_at=now,
                task_risk_class=risk_class,
            )
            for risk_class in risk_classes
        }
        for node_id in nodes
    }
    gates = {
        node_id: node_gates["RESEARCH_EXECUTION"]
        for node_id, node_gates in risk_gates.items()
    }
    tasks = current_tasks(root)
    compiler = read_json(root / "14_ledgers" / "research_opportunity_compiler_state.json")
    candidate_state = read_json(root / "14_ledgers" / "strategy_family_candidate_state.json")
    orchestration = read_json(root / "14_ledgers" / "profit_evidence_orchestration_state.json")
    intervention = read_json(root / "14_ledgers" / "worker_upgrade_intervention_state.json")
    level_gate = read_json(root / "14_ledgers" / "level_gate_v2.json")
    durable = read_json(root / "14_ledgers" / "durable_worker_autonomy_state.json")
    information_gain = current_information_gain(root)
    external = external_recovery_contract(root, gates, intervention)
    selected = sorted(str(value) for value in compiler.get("selected_opportunity_ids") or [])
    dispatch_ready = sorted(
        row["candidate_id"].strip()
        for row in candidate_state.get("candidates") or []
        if isinstance(row, dict) and row.get("dispatch_ready") is True
        and isinstance(row.get("candidate_id"), str) and row["candidate_id"].strip()
    )
    decisions = {node: gate.get("decision") for node, gate in gates.items()}
    condition = runtime_condition(durable, gates)
    research_supply = assess_research_supply(
        root=root,
        information_gain=information_gain,
        task_state=tasks,
        worker_gates=gates,
        compiler_state=compiler,
        candidate_state=candidate_state,
        observed_at=now,
    )
    orchestration_counts = orchestration.get("counts") if isinstance(orchestration, dict) else {}
    orchestration_counts = orchestration_counts if isinstance(orchestration_counts, dict) else {}
    resume_count = orchestration_counts.get("reopen_ready_count")
    orchestration_available = bool(
        orchestration.get("schema_version") == "profit_evidence_orchestration_v1"
        and orchestration.get("projection_only_not_a_task_owner") is True
    )
    resume_ready = (
        orchestration_available and isinstance(resume_count, int)
        and not isinstance(resume_count, bool) and resume_count > 0
    )
    dispatch_blocked = any(value != "ALLOW" for value in decisions.values())
    busy_with_research = (
        research_supply.get("state") == "ACTIVE_RESEARCH"
        and research_supply["inputs"]["worker_health"]["only_dispatch_busy"]
    )

    if external["active"]:
        mode = "BLOCKED_EXTERNAL"
        reason = "WORKER_ADMIN_RECOVERY_REQUIRED"
    elif condition == "WORKER_UNREACHABLE":
        mode = "WAIT_FOR_WORKER_RECOVERY"
        reason = "WORKER_UNREACHABLE"
    elif condition == "IDENTITY_MISMATCH":
        mode = "ENGINEERING_DEGRADED"
        reason = "WORKER_IDENTITY_MISMATCH"
    elif research_supply.get("state") == "ERROR":
        mode = "ENGINEERING_DEGRADED"
        reason = "RESEARCH_ERROR"
    elif dispatch_blocked and not busy_with_research:
        mode = "ENGINEERING_DEGRADED"
        reason = "ACTIVE_WORKER_DISPATCH_BLOCKED"
    elif tasks["active_count"]:
        mode = "ACTIVE_QUEUED"
        reason = "HIGH_VALUE_TASKS_AWAITING_OR_RUNNING"
    elif resume_ready:
        mode = "ACTIVE_RESEARCH_READY"
        reason = "ADMITTED_LINEAGE_RESUME_READY"
    elif dispatch_ready:
        mode = "ACTIVE_RESEARCH_READY"
        reason = "EXECUTABLE_RESEARCH_OPPORTUNITY_READY"
    elif research_supply.get("state") in {"STALLED", "RECHECK_REQUIRED"}:
        mode = "LOW_COST_WAIT"
        reason = "RESEARCH_" + research_supply["state"]
    elif selected and not orchestration_available:
        mode = "ACTIVE_RESEARCH_READY"
        reason = "EXECUTABLE_RESEARCH_OPPORTUNITY_READY"
    elif selected:
        mode = "LOW_COST_WAIT"
        reason = "OPPORTUNITY_SELECTED_BUT_NO_DISPATCHABLE_CANDIDATE"
    elif research_supply.get("state") in {"TRIAL_ELIGIBLE", "ACTIVE_RESEARCH"}:
        mode = "ACTIVE_RESEARCH_READY"
        reason = str(research_supply.get("reason") or "RESEARCH_SUPPLY_TRIAL_ELIGIBLE")
    elif research_supply.get("state") == "RESEARCH_SUPPLY_STARVATION":
        mode = "LOW_COST_WAIT"
        reason = "RESEARCH_SUPPLY_STARVATION"
    elif compiler.get("external_blockers"):
        # Keep an active research-input prerequisite visible at the top level.
        # The information-gain lane may be waiting for sample power at the
        # same time, but that must not hide a separate compiler blocker.
        external_reasons = [
            str(row.get("failure_reason") or "")
            for row in compiler.get("external_blockers") or []
            if isinstance(row, dict) and row.get("failure_reason")
        ]
        mode = "LOW_COST_WAIT"
        reason = str(
            external_reasons[0]
            if external_reasons
            else compiler.get("reason") or "RESEARCH_INPUT_PREREQUISITE_WAIT"
        )
    else:
        mode = "LOW_COST_WAIT"
        reason = (
            information_gain["reason"]
            if information_gain["status"] == "ORTHOGONAL_SAMPLE_WAIT"
            else str(compiler.get("reason") or "NO_HIGH_VALUE_OPPORTUNITY")
        )

    future_oos = collect_not_before(candidate_state)
    wake_conditions = [
        "dedicated observer detects a new typed opportunity or data requirement",
        "canonical task, result, evidence, or authorization state changes",
        "admitted lineage readiness changes and the existing observer can reopen it",
        "sealed OOS not_before metadata becomes due without reading sealed outcomes early",
        "official software baseline or runtime identity changes",
    ]
    if external["active"]:
        wake_conditions.insert(
            0,
            "administrator recovery produces a fresh canonical desired worker identity and clears intervention",
        )
    if compiler.get("external_blockers"):
        wake_conditions.insert(
            0,
            "research compiler external prerequisite becomes fresh or is corrected by a new canonical input",
        )
    material = {
        "mode": mode,
        "reason": reason,
        "root_sha256": root_identity(root)["sha256"],
        "topology": {
            "active_worker_nodes": list(nodes),
            "retired_worker_nodes": list(retired_worker_nodes(root)),
            "policy": load_topology(root).get("policy_id"),
        },
        "worker_gates": {
            node: {
                "decision": gate.get("decision"),
                "blocker_fingerprint": gate.get("blocker_fingerprint"),
            }
            for node, gate in gates.items()
        },
        "worker_risk_decisions": {
            node: {
                risk_class: gate.get("decision")
                for risk_class, gate in node_gates.items()
            }
            for node, node_gates in risk_gates.items()
        },
        "active_tasks": tasks["tasks"],
        "research": {
            "status": information_gain["status"] or compiler.get("status"),
            "reason": reason,
            "selected_opportunity_ids": selected,
            "dispatch_ready_candidate_ids": dispatch_ready,
            "current_source": information_gain["source"],
            "legacy_compiler_reason": compiler.get("reason"),
            "wake": information_gain["wake"],
        },
        "research_supply": {
            "state": research_supply.get("state"),
            "reason": research_supply.get("reason"),
            "owner_attention_required": research_supply.get("owner_attention_required"),
            "next_action_kind": research_supply.get("next_action_kind"),
            "material_fingerprint": research_supply.get("material_fingerprint"),
        },
        "profit_evidence_orchestration": {
            "available": orchestration_available,
            "schema_version": orchestration.get("schema_version"),
            "counts": orchestration_counts,
            "state_fingerprint": orchestration.get("state_fingerprint"),
        },
        "runtime_condition": condition,
        "future_oos_not_before": future_oos,
        "hard_gates": {
            "current_level": level_gate.get("current_level"),
            "verified_positive": level_gate.get("verified_positive"),
            "forward_candidate": level_gate.get("forward_candidate"),
            "live_small": level_gate.get("live_small_readiness"),
        },
    }
    material_fingerprint = hashlib.sha256(
        json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": "autonomy_sleep_wake_state_v2",
        "event": "autonomy_sleep_wake_state",
        "generated_at": now.isoformat(),
        "mode": mode,
        "reason": reason,
        "material_fingerprint": material_fingerprint,
        "active_control_plane_owner": "cloud-hub-01 / Hermes",
        "task_generation_owner": "observer_candidate_bridge dedicated cron",
        "projection_writer": "systemd:quant-fabric-autonomy-sleep-wake.timer",
        "qq_alert_consumer": "Hermes no_agent worker-sleep-sentinel (read-only)",
        # Activity display must not relax the original new-dispatch rejection.
        "task_generation_allowed": not dispatch_blocked and mode not in {
            "BLOCKED_EXTERNAL", "ENGINEERING_DEGRADED", "WAIT_FOR_WORKER_RECOVERY"
        },
        "task_generation_by_risk_class": {
            risk_class: bool(nodes) and all(
                node_gates[risk_class].get("decision") == "ALLOW"
                for node_gates in risk_gates.values()
            )
            for risk_class in risk_classes
        },
        "duplicate_task_emission_forbidden": True,
        "root": root_identity(root),
        "topology": material["topology"],
        "worker_dispatch": gates,
        "worker_dispatch_by_risk_class": risk_gates,
        "task_state": tasks,
        "research_state": material["research"],
        "research_supply": research_supply,
        "profit_evidence_orchestration": {
            "available": orchestration_available,
            "schema_version": orchestration.get("schema_version"),
            "counts": orchestration_counts,
            "state_fingerprint": orchestration.get("state_fingerprint"),
            "lineages": orchestration.get("lineages") if orchestration_available else [],
        },
        "runtime_condition": condition,
        "future_oos_not_before": future_oos,
        "external_recovery": external,
        "wake_contract": {
            "observer_schedule": "4-59/10 * * * *",
            "sentinel_schedule": "every 30m",
            "next_check_not_after": (now + timedelta(minutes=30)).isoformat(),
            "wake_conditions": wake_conditions,
            "dedup_semantics": "append transition only when material_fingerprint changes",
        },
        "hard_gates": material["hard_gates"],
        "trading_boundary": {
            "forward_dry_run_changed": False,
            "live_small_changed": False,
            "real_trading_changed": False,
            "funds_or_api_keys_changed": False,
        },
    }


def legacy_projection(state):
    projected = {}
    for node_id, gate in state.get("worker_dispatch", {}).items():
        age = gate.get("canonical_runtime_age_seconds")
        projected[node_id] = {
            "state": "ok" if gate.get("dispatch_eligible") else "blocked_external",
            "decision": gate.get("decision"),
            "blockers": gate.get("blockers") or [],
            "age_h": round(age / 3600, 2) if isinstance(age, (int, float)) else None,
            "last_seen_ts": gate.get("canonical_runtime_observed_at"),
            "last_check_ts": state.get("generated_at"),
            "canonical_identity": gate.get("canonical_identity") or {},
        }
    projected["_meta"] = {
        "schema_version": "worker_sleep_sentinel_compat_v3",
        "canonical_source": str(LEDGERS / "autonomy_sleep_wake_state.json"),
        "mode": state.get("mode"),
        "material_fingerprint": state.get("material_fingerprint"),
    }
    return projected


def transition_message(state):
    blocked = ",".join(
        row.get("node_id") or "unknown"
        for row in (state.get("external_recovery") or {}).get("nodes") or []
    )
    suffix = f" blocked={blocked}" if blocked else ""
    if (state.get("research_supply") or {}).get("state") == "ERROR" and state.get("reason") != "RESEARCH_ERROR":
        suffix += " research_error=ERROR"
    return (
        f"AUTONOMY {state['mode']}: {state['reason']}; "
        f"active_tasks={state['task_state']['active_count']}{suffix}; "
        f"fingerprint={state['material_fingerprint'][:16]}"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--root", default=str(ROOT))
    args = parser.parse_args()
    root = Path(args.root)
    state_path = root / "14_ledgers" / "autonomy_sleep_wake_state.json"
    events_path = root / "14_ledgers" / "autonomy_sleep_wake_events.jsonl"
    legacy_path = root / "14_ledgers" / "worker_sleep_sentinel_state.json"
    lock_path = Path("/run/lock/quant-fabric-autonomy-sleep-wake.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as lock_handle:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if root.resolve() == ROOT.resolve():
            guard_recovery = (
                safe_probe_recovery_status()
                if args.plan_only
                else run_safe_probe_recovery(producer="autonomy_sleep_wake")
            )
        else:
            guard_recovery = {
                "action": "SKIPPED_NON_PRODUCTION_ROOT",
                "semantic_state": "LOCAL_GUARD_DEFERRED",
                "response_observed": False,
            }
        state = evaluate_autonomy_state(root=root)
        state["binance_guard_recovery"] = guard_recovery
        previous = read_json(state_path)
        changed = previous.get("material_fingerprint") != state.get("material_fingerprint")
        state["transition"] = {
            "changed": changed,
            "previous_mode": previous.get("mode"),
            "previous_material_fingerprint": previous.get("material_fingerprint"),
        }
        if args.plan_only:
            print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        atomic_write_json(state_path, state)
        atomic_write_json(legacy_path, legacy_projection(state))
        write_projection(root, state["research_supply"])
        if changed:
            append_jsonl(events_path, state)
        if changed or args.verbose:
            print(transition_message(state))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
