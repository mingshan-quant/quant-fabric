#!/usr/bin/env python3
"""Build the V6 decision-to-evolution shadow state without dispatching tasks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
FACTORY = LEDGERS / "bnb_factory_state.json"
NODE_STATE = LEDGERS / "latest_node_state.json"
OUTPUT = LEDGERS / "v6_evolution_shadow_state.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
STRATEGY_ARTIFACTS = LEDGERS / "strategy_artifact_registry.json"
BASELINE_LINEAGES = LEDGERS / "baseline_lineage_registry.json"
FEE_SENSITIVITY_STATE = LEDGERS / "fee_sensitivity_research_state.json"
RADAR_STATE = LEDGERS / "bnb_exploration_radar_state.json"
EXECUTION_QUALITY = LEDGERS / "execution_quality_ledger.jsonl"
STRATEGY_FAMILY_CANDIDATES = LEDGERS / "strategy_family_candidate_state.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def build_state(factory: dict[str, Any], node_state: dict[str, Any]) -> dict[str, Any]:
    scheduler = factory.get("scheduler") or {}
    cluster = scheduler.get("temporal_failure_cluster") or {}
    temporal = factory.get("temporal_robustness") or {}
    radar = scheduler.get("strategy_family_radar") or {}
    level = factory.get("level_gate") or {}
    parent_state = (scheduler.get("next_experiment") or {}).get("state") or "UNKNOWN"
    all_rejected = bool(cluster.get("all_rejected"))
    no_parent = radar.get("classification") == "RADAR_NO_ELIGIBLE_PARENT"
    artifact_registry = read_json(STRATEGY_ARTIFACTS)
    lineage_registry = read_json(BASELINE_LINEAGES)
    artifacts = artifact_registry.get("artifacts") or []
    lineages = lineage_registry.get("lineages") or []
    loadable_artifacts = sum(bool(row.get("loadable_contract")) for row in artifacts)
    reproducible_lineages = sum(bool(row.get("reproducible")) for row in lineages)
    fee_lineages = sum(bool(row.get("fee_sensitivity_eligible")) for row in lineages)
    fee_state = read_json(FEE_SENSITIVITY_STATE)
    fee_attempt = fee_state.get("latest_attempt") or {}
    fee_sensitivity_complete = bool(
        str(fee_attempt.get("result_status") or "").lower()
        in {"success", "completed"}
        and not str(fee_attempt.get("failure_class") or "")
        and (fee_attempt.get("best_sample") or {}).get("status_ok") is True
    )
    radar_state = read_json(RADAR_STATE)
    candidate_state = read_json(STRATEGY_FAMILY_CANDIDATES)
    active_candidate = candidate_state.get("active_candidate") or {}
    candidate_ready = bool(
        candidate_state.get("status") == "CANDIDATE_READY"
        and active_candidate.get("dispatch_ready")
    )
    eq_tail = read_jsonl_tail(
        EXECUTION_QUALITY,
        limit=5000,
        max_bytes=32 * 1024 * 1024,
        include_recovered=True,
    )
    tested_families = sorted({
        str(
            row.get("strategy_family_label")
            or (row.get("parameter_set") or {}).get("strategy_family")
            or ""
        )
        for row in (
            list(radar_state.get("latest_rows") or [])
            + list(eq_tail.get("records") or [])
        )
        if isinstance(row, dict)
        and str(row.get("pair") or factory.get("asset") or "")
        == str(factory.get("asset") or "BNB/USDT:USDT")
        and str(
            row.get("strategy_family_label")
            or (row.get("parameter_set") or {}).get("strategy_family")
            or ""
        )
    })

    if candidate_ready:
        hypothesis_state = "RESEARCH_ARTIFACT_READY"
        router_decision = "RESEARCH_ONLY_NEW_FAMILY_ARTIFACT"
        reason = (
            f"validated artifact {active_candidate.get('candidate_id')} is ready "
            f"for fixed {active_candidate.get('candidate_stage')} evidence"
        )
    elif fee_lineages and not fee_sensitivity_complete:
        hypothesis_state = "GATED_FEE_SENSITIVITY_READY"
        router_decision = "RESEARCH_ONLY_FEE_SENSITIVITY"
        reason = (
            "a loadable strategy and reproducible baseline exist; emit one "
            "fee-only comparison after the target worker reports capability"
        )
    elif (
        fee_sensitivity_complete
        and all_rejected
        and (no_parent or parent_state == "PARENT_COLD_ARCHIVE_READY")
    ):
        hypothesis_state = "WAIT_NEW_FAMILY_HYPOTHESIS"
        router_decision = "WAIT_WITH_REASON"
        reason = (
            "current parent and bounded selector are rejected and the fee-only "
            "comparison is complete; a new loadable family artifact is required"
        )
    else:
        hypothesis_state = "REVIEW_EVIDENCE_GAP"
        router_decision = "SHADOW_REVIEW"
        reason = "canonical evidence changed; re-evaluate the smallest falsifiable affected-slice"

    workers = {}
    for node in ("local-01", "local-02"):
        row = node_state.get(node)
        if not isinstance(row, dict):
            row = (node_state.get("workers") or {}).get(node) or {}
        timestamp = row.get("timestamp") or row.get("last_seen")
        heartbeat_ok = None
        if timestamp:
            try:
                heartbeat_at = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
                if heartbeat_at.tzinfo is None:
                    heartbeat_at = heartbeat_at.replace(tzinfo=timezone.utc)
                heartbeat_ok = (
                    datetime.now(timezone.utc) - heartbeat_at.astimezone(timezone.utc)
                ).total_seconds() <= 1800
            except ValueError:
                heartbeat_ok = None
        workers[node] = {
            "worker_version": row.get("worker_version") or row.get("version") or "UNKNOWN",
            "heartbeat_ok": row.get("heartbeat_ok") if row.get("heartbeat_ok") is not None else heartbeat_ok,
            "current_task": row.get("current_task") or "",
        }

    core = {
        "schema_version": "v6.0-shadow-1",
        "mode": "SHADOW_NO_DISPATCH",
        "asset": factory.get("asset") or "BNB/USDT:USDT",
        "failure_cluster_engine": {
            "status": "ACTIVE_SHADOW",
            "cluster_state": cluster.get("state") or "UNKNOWN",
            "loss_cluster_counts": cluster.get("loss_cluster_counts") or {},
            "source_task_id": cluster.get("source_task_id") or "",
            "known_disproved_hypotheses": list((cluster.get("variants") or {}).keys()),
        },
        "hypothesis_generator": {
            "status": hypothesis_state,
            "single_change_rule": True,
            "artifact_and_lineage_gate_required": True,
            "pre_emit_gate_version": "hypothesis_pre_emit_gate_v1",
            "requires_new_family": bool(
                (cluster.get("wide_hold_near_positive_gap") or {}).get("requires_new_regime_hypothesis")
                or (fee_sensitivity_complete and parent_state == "PARENT_COLD_ARCHIVE_READY")
            ),
            "reason": reason,
        },
        "strategy_family_gap": {
            "status": (
                "LOADABLE_NEW_FAMILY_ARTIFACT_READY"
                if candidate_ready
                else "WAIT_LOADABLE_NEW_FAMILY_ARTIFACT"
                if router_decision == "WAIT_WITH_REASON"
                else "NOT_ACTIVE"
            ),
            "tested_families": tested_families,
            "fee_sensitivity_complete": fee_sensitivity_complete,
            "artifact_required": router_decision == "WAIT_WITH_REASON",
            "dispatch_permitted": candidate_ready,
            "gate": (
                "new family must have a loadable artifact, one declared novelty, "
                "lookahead/recursive analysis plan, minimum sample, OOS plan, and rollback"
            ),
        },
        "strategy_family_candidate": {
            "status": candidate_state.get("status") or "MISSING",
            "candidate_id": active_candidate.get("candidate_id") or "",
            "candidate_stage": active_candidate.get("candidate_stage") or "",
            "declared_novelty": active_candidate.get("declared_novelty") or "",
            "artifact_sha256": active_candidate.get("artifact_sha256_actual") or "",
            "state_path": str(STRATEGY_FAMILY_CANDIDATES),
            "research_only": True,
            "live_forbidden": True,
        },
        "parent_lineage_engine": {
            "status": parent_state,
            "historical_robust": temporal.get("historical_robust"),
            "temporal_classification": temporal.get("classification") or "UNKNOWN",
            "eligible_parent_count": radar.get("candidate_count", 0),
        },
        "high_value_task_router": {
            "status": "ACTIVE_GATED",
            "decision": router_decision,
            "dispatch_permitted": router_decision in {
                "RESEARCH_ONLY_FEE_SENSITIVITY",
                "RESEARCH_ONLY_NEW_FAMILY_ARTIFACT",
            },
            "dispatch_rule": (
                "Only tasks with pre_emit_gate=PASS, a loadable artifact, "
                "and reproducible baseline lineage may enter the task ledger."
            ),
            "loadable_artifact_count": loadable_artifacts,
            "reproducible_lineage_count": reproducible_lineages,
            "fee_sensitivity_eligible_lineage_count": fee_lineages,
            "fee_sensitivity_complete": fee_sensitivity_complete,
            "strategy_artifact_registry": str(STRATEGY_ARTIFACTS),
            "baseline_lineage_registry": str(BASELINE_LINEAGES),
            "live_forbidden": True,
            "forward_forbidden": True,
            "reason": reason,
        },
        "worker_value_saturator": {
            "status": "OBSERVE_ONLY",
            "workers": workers,
            "policy": "do not manufacture work; route only falsifiable tasks with explicit evidence value",
        },
        "near_positive_gate_v2": {
            "near_positive": scheduler.get("near_positive", 0),
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
            "historical_diagnostic_only": True,
        },
        "decision_to_evolution_loop": {
            "status": (
                "CLOSED_WITH_ACTION_READY"
                if candidate_ready
                else "CLOSED_WITH_WAIT_REASON"
                if router_decision == "WAIT_WITH_REASON"
                else "SHADOW_REVIEW"
            ),
            "next_action": router_decision,
            "owner": "Hub",
            "codex_escalation_condition": "new handler/schema/runtime gap with reproducible evidence",
            "ming_shan_required": False,
        },
        "level_source": {
            "trading_level": level.get("current_level") or "UNKNOWN",
            "factory_autonomy": (level.get("factory_autonomy_maturity") or {}).get("grade") or "UNKNOWN",
        },
        "source_paths": [
            str(FACTORY),
            str(NODE_STATE),
            str(FEE_SENSITIVITY_STATE),
            str(RADAR_STATE),
            str(EXECUTION_QUALITY),
            str(STRATEGY_FAMILY_CANDIDATES),
        ],
    }
    core["state_fingerprint"] = stable_hash(core)
    return core


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    factory = read_json(FACTORY)
    if not factory:
        raise SystemExit(f"missing or invalid factory state: {FACTORY}")
    state = build_state(factory, read_json(NODE_STATE))
    previous = read_json(OUTPUT)
    state["generated_at"] = now_iso()

    if args.dry_run:
        print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    atomic_write_json(OUTPUT, state)
    if previous.get("state_fingerprint") != state["state_fingerprint"]:
        event = {
            "event": "self_audit_action",
            "action_id": f"v6-evolution-shadow-{state['state_fingerprint'][:16]}",
            "action_type": "v6_decision_to_evolution_shadow_refresh",
            "timestamp": state["generated_at"],
            "asset": state["asset"],
            "verdict": state["decision_to_evolution_loop"]["status"],
            "output_path": str(OUTPUT),
            "state_fingerprint": state["state_fingerprint"],
            "live_forbidden": True,
        }
        with SELF_AUDIT.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    print(str(OUTPUT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
