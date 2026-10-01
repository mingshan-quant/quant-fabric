#!/usr/bin/env python3
"""Exercise the receiving-side v2 sidecar pin contract without writing tasks."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from hypothesis_execution_gate import annotate_task
from observer_candidate_bridge import (
    HANDLER_MAP,
    bnb_strategy_family_artifact_candidate,
    build_task,
    latest_market_context,
)
from safe_task_ingestion import ingest_tasks


ROOT = Path("/opt/quant-fabric")
CANDIDATE_ID = "cross_asset_funding_oi_price_divergence_reversal_v1"
V82_CAPABILITY = "futures_microstructure_sidecar_gap_exclusion_v1123_82"


def main() -> int:
    candidate = bnb_strategy_family_artifact_candidate()
    if candidate is None:
        raise SystemExit("normal_worker_resource_gate_not_open")
    if candidate.get("candidate_id") != CANDIDATE_ID:
        raise SystemExit("expected_n1_not_active_candidate")
    task = build_task(
        "bnb_strategy_family_artifact",
        HANDLER_MAP["bnb_strategy_family_artifact"],
        datetime.now(timezone.utc).strftime("%Y%m%d"),
        market_context=latest_market_context(),
        candidate=candidate,
    )
    if not task:
        raise SystemExit("normal_observer_task_not_constructed")
    pre_emit = annotate_task(task)
    if pre_emit.get("status") != "PASS":
        raise SystemExit(
            "normal_observer_pre_emit_rejected:" + json.dumps(pre_emit, sort_keys=True)
        )
    if task.get("require_worker_version") != "V1.1.23.82":
        raise SystemExit("v82_version_pin_missing")
    if V82_CAPABILITY not in set(task.get("required_capabilities") or []):
        raise SystemExit("v82_capability_pin_missing")
    accepted = ingest_tasks(
        [task],
        source="sidecar_data_quality_builder_test",
        protect_hot=False,
        dry_run=True,
        payload_label="sidecar_v2_admission_positive",
    )
    if accepted["manifest"].get("errors"):
        raise SystemExit("v2_task_rejected:" + json.dumps(accepted["manifest"]["errors"]))
    stale = copy.deepcopy(task)
    stale["task_id"] += "-stale-pin"
    stale["require_worker_version"] = "V1.1.23.39"
    stale["required_capabilities"] = [
        item for item in stale["required_capabilities"] if item != V82_CAPABILITY
    ]
    rejected = ingest_tasks(
        [stale],
        source="sidecar_data_quality_builder_test",
        protect_hot=False,
        dry_run=True,
        payload_label="sidecar_v2_admission_negative",
    )
    errors = json.dumps(rejected["manifest"].get("errors") or [])
    if "worker_version_pin_missing" not in errors or "required_capability_pin_missing" not in errors:
        raise SystemExit("stale_pin_not_rejected:" + errors)
    print(json.dumps({
        "positive_admission_errors": accepted["manifest"].get("errors") or [],
        "negative_rejection": errors,
        "require_worker_version": task.get("require_worker_version"),
        "required_capabilities": task.get("required_capabilities"),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
