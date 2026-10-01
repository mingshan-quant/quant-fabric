#!/usr/bin/env python3
"""Focused builder-side regression tests for dispatch and lifecycle truth."""

from __future__ import annotations

import json
import contextlib
import io
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import research_lifecycle_truth as truth
import strategy_family_candidate_engine as candidate_engine
import strategy_family_proposer as proposer
import worker_dispatch_gate as dispatch_gate
import observer_candidate_bridge as bridge


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, sort_keys=True) + "\n")


def bind_truth_root(root: Path) -> None:
    truth.ROOT = root
    truth.LEDGERS = root / "14_ledgers"
    truth.STATE = truth.LEDGERS / "research_lifecycle_truth_state.json"
    truth.COMPILER = truth.LEDGERS / "research_opportunity_compiler_state.json"
    truth.FRONTEND = truth.LEDGERS / "strategy_research_frontend_state.json"
    truth.CANDIDATES = truth.LEDGERS / "strategy_family_candidate_state.json"
    truth.TASKS = truth.LEDGERS / "tasks.jsonl"
    truth.RESULTS = truth.LEDGERS / "results.jsonl"
    truth.EVIDENCE = truth.LEDGERS / "evidence_index.jsonl"
    truth.NODES = truth.LEDGERS / "latest_node_state.json"
    truth.RESULT_CONSUMER = root / "10_scripts/evidence_index_bnb_min_backtest_absorber.py"


def base_fixture(root: Path) -> tuple[str, str]:
    candidate_id = "btc_typed_candidate_v1"
    task_id = "observer-organ-btc-typed-001"
    write_json(truth.COMPILER, {
        "status": "OPPORTUNITY_READY",
        "selected_opportunity_ids": ["opportunity-test"],
        "cards": [{
            "opportunity_id": "opportunity-test",
            "candidate_id": candidate_id,
            "execution_asset": "BTC/USDT:USDT",
            "selected": True,
            "eligible": True,
        }],
    })
    write_json(truth.FRONTEND, {"status": "WAIT_WITH_REASON"})
    write_json(truth.CANDIDATES, {"candidates": [], "active_candidate": None})
    write_json(truth.NODES, {"workers": {"local-01": {}}})
    truth.RESULT_CONSUMER.parent.mkdir(parents=True, exist_ok=True)
    truth.RESULT_CONSUMER.write_text("# fixture\n", encoding="utf-8")
    truth.EVIDENCE.touch()
    return candidate_id, task_id


def test_lifecycle_states() -> list[str]:
    passed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="qf-lifecycle-test-") as raw:
        root = Path(raw)
        bind_truth_root(root)
        candidate_id, task_id = base_fixture(root)
        assert truth.project(write=False)["lifecycle_state"] == "ELIGIBLE_AWAITING_MATERIALIZATION"
        passed.append("eligible_not_running")

        candidate = {
            "candidate_id": candidate_id,
            "loadable_contract": True,
            "dispatch_ready": True,
        }
        write_json(truth.CANDIDATES, {"candidates": [candidate], "active_candidate": candidate})
        assert truth.project(write=False)["lifecycle_state"] == "DISPATCH_READY_AWAITING_CONSUMPTION"
        passed.append("dispatch_ready_not_running")

        task = {
            "event": "task_lifecycle", "task_id": task_id, "status": "pending",
            "target_node": "local-01", "params": {"candidate_id": candidate_id},
            "_v8_commit_seq": 1,
        }
        append_jsonl(truth.TASKS, task)
        assert truth.project(write=False)["lifecycle_state"] == "TASK_CREATED"
        passed.append("task_created_not_claimed")

        expiry = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        task.update({
            "status": "claimed", "claim_id": "claim-1", "claimed_by": "local-01",
            "claimed_at": datetime.now(timezone.utc).isoformat(),
            "lease_expires_at": expiry, "_v8_commit_seq": 2,
        })
        append_jsonl(truth.TASKS, task)
        assert truth.project(write=False)["lifecycle_state"] == "CLAIMED"
        passed.append("claim_not_running_without_checkpoint")

        task.update({"lease_renewed_at": datetime.now(timezone.utc).isoformat(), "_v8_commit_seq": 3})
        task["worker_generation"] = "runtime-1"
        append_jsonl(truth.TASKS, task)
        write_json(truth.NODES, {"workers": {"local-01": {
            "current_task": task_id,
            "runtime_instance_id": "runtime-old",
            "startup_owner": "task_scheduler_worker_host",
            "capabilities": ["worker_persistent_supervisor_v1123_42"],
            "canonical_runtime_observed_at": datetime.now(timezone.utc).isoformat(),
        }}})
        stale_generation = truth.project(write=False)
        assert stale_generation["lifecycle_state"] == "CLAIMED"
        assert stale_generation["executor"]["generation_match"] is False
        passed.append("old_worker_generation_cannot_prove_running")

        write_json(truth.NODES, {"workers": {"local-01": {
            "current_task": task_id,
            "runtime_instance_id": "runtime-1",
            "startup_owner": "task_scheduler_worker_host",
            "capabilities": ["worker_persistent_supervisor_v1123_42"],
            "canonical_runtime_observed_at": (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),
        }}})
        stale_snapshot = truth.project(write=False)
        assert stale_snapshot["lifecycle_state"] == "CLAIMED"
        assert stale_snapshot["executor"]["runtime_fresh"] is False
        passed.append("stale_worker_snapshot_cannot_prove_running")

        write_json(truth.NODES, {"workers": {"local-01": {
            "current_task": task_id,
            "runtime_instance_id": "runtime-1",
            "startup_owner": "task_scheduler_worker_host",
            "capabilities": ["worker_persistent_supervisor_v1123_42"],
            "canonical_runtime_observed_at": datetime.now(timezone.utc).isoformat(),
        }}})
        assert truth.project(write=False)["lifecycle_state"] == "RESEARCH_RUNNING_DURABLY"
        first_restart_projection = truth.project(write=False)
        second_restart_projection = truth.project(write=False)
        assert first_restart_projection["state_fingerprint"] == second_restart_projection["state_fingerprint"]
        passed.extend([
            "worker_offline_to_fresh_generation_resumes_running_projection",
            "durable_running_requires_all_proofs",
            "projection_restart_is_idempotent",
        ])

        task.update({"status": "success", "completed_at": datetime.now(timezone.utc).isoformat(), "_v8_commit_seq": 4})
        append_jsonl(truth.TASKS, task)
        append_jsonl(truth.RESULTS, {"task_id": task_id, "result_id": "result-1", "status": "success"})
        assert truth.project(write=False)["lifecycle_state"] == "TERMINAL"
        passed.append("terminal_not_absorbed")

        append_jsonl(truth.EVIDENCE, {"source_task_id": task_id, "evidence_id": "evidence-1"})
        assert truth.project(write=False)["lifecycle_state"] == "EVIDENCE_ABSORBED"
        passed.append("evidence_absorbed")
    return passed


def test_current_wait_ignores_historical_candidate_projection() -> list[str]:
    with tempfile.TemporaryDirectory(prefix="qf-lifecycle-current-wait-") as raw:
        root = Path(raw)
        bind_truth_root(root)
        write_json(truth.COMPILER, {
            "status": "WAIT_WITH_REASON",
            "selected_opportunity_ids": [],
            "cards": [],
        })
        write_json(truth.FRONTEND, {
            "status": "WAIT_WITH_REASON",
            "active_candidate_id": None,
        })
        historical = {
            "candidate_id": "historical-rejected-candidate",
            "loadable_contract": True,
            "dispatch_ready": True,
        }
        write_json(truth.CANDIDATES, {
            "status": "CANDIDATE_READY",
            "active_candidate": historical,
            "candidates": [historical],
        })
        write_json(truth.NODES, {"workers": {"local-01": {}}})
        projected = truth.project(write=False)
        assert projected["lifecycle_state"] == "NO_RESEARCH_CANDIDATE"
        assert projected["candidate_id"] is None
        assert projected["task_id"] is None
    return ["current_compiler_wait_does_not_revive_historical_candidate"]


def test_candidate_projection_obeys_current_compiler() -> list[str]:
    stale = {
        "candidate_id": "stale-candidate",
        "generated_by": "research_opportunity_compiler_v1",
        "stage": "DISCOVERY_READY",
        "dispatch_ready": True,
    }
    current = {
        "candidate_id": "current-candidate",
        "generated_by": "research_opportunity_compiler_v1",
        "stage": "DISCOVERY_READY",
        "dispatch_ready": True,
    }
    legacy = {
        "candidate_id": "legacy-reviewed-candidate",
        "generated_by": "legacy_reviewed_path",
        "stage": "DISCOVERY_READY",
        "dispatch_ready": True,
    }
    rows = [stale, current, legacy]
    candidate_engine.apply_current_compiler_dispatch_gate(rows, {
        "status": "OPPORTUNITY_READY",
        "selected_opportunity_ids": ["op-current"],
        "cards": [{
            "opportunity_id": "op-current",
            "candidate_id": "current-candidate",
            "eligible": True,
            "selected": True,
        }],
    })
    assert stale["dispatch_ready"] is False
    assert stale["dispatch_suppressed_by_current_compiler"] is True
    assert current["dispatch_ready"] is True
    assert legacy["dispatch_ready"] is True
    candidate_engine.apply_current_compiler_dispatch_gate([current], {
        "status": "WAIT_WITH_REASON",
        "selected_opportunity_ids": [],
        "cards": [],
    })
    assert current["dispatch_ready"] is False
    return [
        "candidate_projection_suppresses_stale_compiler_contract",
        "candidate_projection_preserves_current_selected_contract",
        "candidate_projection_preserves_legacy_reviewed_lane",
        "compiler_wait_suppresses_all_compiler_origin_dispatch",
    ]


def test_cross_asset_compiler_projection() -> list[str]:
    original = proposer.OPPORTUNITY_COMPILER_STATE
    passed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="qf-compiler-scope-test-") as raw:
        path = Path(raw) / "compiler.json"
        write_json(path, {"selected_opportunity_ids": ["btc-opportunity"], "cards": [
            {"opportunity_id": "btc-opportunity", "candidate_id": "btc-card", "execution_asset": "BTC/USDT:USDT", "eligible": True, "selected": True},
            {"candidate_id": "bnb-card", "execution_asset": "BNB/USDT:USDT", "eligible": True},
            {"candidate_id": "btc-old", "execution_asset": "BTC/USDT:USDT", "eligible": False, "blocked_reasons": ["candidate_economic_trial_observed"]},
        ]})
        proposer.OPPORTUNITY_COMPILER_STATE = path
        assert proposer.select_research_asset({}, {"candidates": []}) == "BTC/USDT:USDT"
        assert [row["candidate_id"] for row in proposer.compiler_blueprints_for_asset("BTC/USDT:USDT")] == ["btc-card", "btc-old"]
        assert [row["candidate_id"] for row in proposer.compiler_blueprints_for_asset("BNB/USDT:USDT")] == ["bnb-card"]
        assert proposer.compiler_blueprints_for_asset("ETH/USDT:USDT") == []
        assert proposer.compiler_superseded_candidate_ids() == {"btc-old"}
        passed.extend([
            "compiler_selected_asset_owns_materialization_lane",
            "btc_compiler_card_visible_only_to_btc",
            "bnb_compiler_card_visible_only_to_bnb",
            "unrelated_asset_does_not_receive_card",
            "observed_trial_releases_current_candidate_slot",
        ])
    proposer.OPPORTUNITY_COMPILER_STATE = original
    return passed


def test_worker_dispatch_edges() -> list[str]:
    now = datetime.now(timezone.utc)
    worker = {
        "canonical_authoritative": True,
        "worker_version": "1.1.23.94",
        "package_hash": "a" * 64,
        "runtime_source_hash": "b" * 64,
        "runtime_instance_id": "runtime-94",
        "startup_owner": "task_scheduler_worker_host",
        "capabilities": ["cap-a", "worker_persistent_supervisor_v1123_42"],
        "canonical_runtime_observed_at": now.isoformat(),
        "current_task": "",
        "current_claim_id": "",
    }

    def snapshots(value: dict) -> dict:
        return {
            "latest_node_state": {"workers": {"local-01": value}},
            "intervention": {"nodes": {}},
            "durable": {"status": "DURABLE_AUTONOMY_PROVEN", "workers": {}},
            "manifest": {
                "worker_version": "1.1.23.94",
                "package_hash": "a" * 64,
                "source_hash": "b" * 64,
                "capabilities": ["cap-a"],
            },
            "topology": {"retired_worker_nodes": []},
        }

    common = {
        "node_id": "local-01",
        "required_capabilities": ["cap-a"],
        "require_idle": True,
        "task_risk_class": "RESEARCH_EXECUTION",
        "observed_at": now,
    }
    exact = dispatch_gate.evaluate_worker_dispatch(
        **common, required_version="V1.1.23.94", snapshots=snapshots(worker)
    )
    assert exact["decision"] == "ALLOW"
    higher = dispatch_gate.evaluate_worker_dispatch(
        **common, required_version="V1.1.23.39", snapshots=snapshots(worker)
    )
    assert higher["decision"] == "ALLOW"
    missing = dispatch_gate.evaluate_worker_dispatch(
        **{**common, "required_capabilities": ["cap-missing"]},
        required_version="V1.1.23.39",
        snapshots=snapshots(worker),
    )
    assert missing["decision"] == "DENY"
    assert any(item.startswith("missing_capabilities:") for item in missing["blockers"])
    stale_worker = dict(worker)
    stale_worker["canonical_runtime_observed_at"] = (now - timedelta(minutes=10)).isoformat()
    stale = dispatch_gate.evaluate_worker_dispatch(
        **common, required_version="V1.1.23.39", snapshots=snapshots(stale_worker)
    )
    assert stale["dispatch_eligible"] is False
    assert "canonical_runtime_stale" in stale["blockers"]
    busy_worker = dict(worker)
    busy_worker["current_task"] = "another-task"
    busy = dispatch_gate.evaluate_worker_dispatch(
        **common, required_version="V1.1.23.39", snapshots=snapshots(busy_worker)
    )
    assert busy["dispatch_eligible"] is False
    assert "worker_busy" in busy["blockers"]
    return [
        "worker_version_exact_minimum_allowed",
        "worker_version_above_minimum_allowed",
        "missing_worker_capability_denied",
        "stale_worker_runtime_denied",
        "busy_worker_denied_without_duplicate_dispatch",
    ]


def test_result_absorption_precedes_candidate_projection() -> list[str]:
    calls: list[str] = []
    original_continuity = bridge.refresh_continuity_absorption
    original_backtest = bridge.refresh_strategy_backtest_absorption
    original_v7 = bridge.v7_observer_candidates
    try:
        bridge.refresh_continuity_absorption = lambda: calls.append("continuity") or {"status": "ok"}
        bridge.refresh_strategy_backtest_absorption = lambda: calls.append("backtest") or {"status": "ok"}
        bridge.v7_observer_candidates = lambda refresh_state=False: calls.append("candidate") or []
        bridge.refresh_observer_control_inputs()
        assert calls == ["continuity", "backtest", "candidate"]
    finally:
        bridge.refresh_continuity_absorption = original_continuity
        bridge.refresh_strategy_backtest_absorption = original_backtest
        bridge.v7_observer_candidates = original_v7
    return ["terminal_result_absorption_precedes_candidate_projection"]


def test_absorber_stdout_is_contained() -> list[str]:
    original = bridge.absorb_futures_data_continuity
    try:
        bridge.absorb_futures_data_continuity = lambda: print("absorber-noise") or 0
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            result = bridge.refresh_continuity_absorption()
        assert captured.getvalue() == ""
        assert result["status"] == "ok"
    finally:
        bridge.absorb_futures_data_continuity = original
    return ["absorber_stdout_does_not_corrupt_observer_json"]


def test_stale_compiler_candidate_cannot_dispatch() -> list[str]:
    original = bridge.RESEARCH_OPPORTUNITY_COMPILER_STATE
    with tempfile.TemporaryDirectory(prefix="qf-compiler-admission-test-") as raw:
        path = Path(raw) / "compiler.json"
        bridge.RESEARCH_OPPORTUNITY_COMPILER_STATE = str(path)
        candidate = {
            "candidate_id": "btc-old",
            "generated_by": "research_opportunity_compiler_v1",
        }
        write_json(path, {"status": "WAIT_WITH_REASON", "selected_opportunity_ids": [], "cards": [{
            "candidate_id": "btc-old",
            "eligible": False,
            "selected": False,
            "blocked_reasons": ["candidate_economic_trial_observed"],
        }]})
        assert bridge.compiler_candidate_is_current(candidate) is False
        write_json(path, {"status": "OPPORTUNITY_READY", "selected_opportunity_ids": ["opp-new"], "cards": [{
            "opportunity_id": "opp-new",
            "candidate_id": "btc-old",
            "eligible": True,
            "selected": True,
        }]})
        assert bridge.compiler_candidate_is_current(candidate) is True
        assert bridge.compiler_candidate_is_current({"generated_by": "legacy_reviewed_path"}) is True
    bridge.RESEARCH_OPPORTUNITY_COMPILER_STATE = original
    return [
        "stale_compiler_candidate_is_suppressed",
        "current_selected_compiler_candidate_is_dispatchable",
        "legacy_noncompiler_lane_remains_compatible",
    ]


def main() -> None:
    passed = (
        test_cross_asset_compiler_projection()
        + test_result_absorption_precedes_candidate_projection()
        + test_absorber_stdout_is_contained()
        + test_stale_compiler_candidate_cannot_dispatch()
        + test_worker_dispatch_edges()
        + test_lifecycle_states()
        + test_current_wait_ignores_historical_candidate_projection()
        + test_candidate_projection_obeys_current_compiler()
    )
    print(json.dumps({"status": "PASS", "passed": passed, "count": len(passed)}, indent=2))


if __name__ == "__main__":
    main()
