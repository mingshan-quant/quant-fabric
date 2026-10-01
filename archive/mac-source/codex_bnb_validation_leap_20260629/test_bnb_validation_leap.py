#!/usr/bin/env python3
import hashlib
import importlib.util
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


observer = load("observer_candidate_bridge", "observer_candidate_bridge.py")
absorber = load(
    "evidence_index_parameter_matrix_absorber",
    "evidence_index_parameter_matrix_absorber.py",
)


def test_real_oos_is_insufficient():
    evidence_path = HERE / "oos_evidence.json"
    document = json.loads(evidence_path.read_text(encoding="utf-8"))
    absorber.INBOX = HERE
    record = {
        "node_id": "local-02",
        "task_id": document["task_id"],
        "stored_as": evidence_path.name,
        "content_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        "timestamp": document["created_at"],
        "_evidence_index_line": 1,
    }
    entries, error = absorber.extract_entries(record, 1, [1])
    assert not error
    assert len(entries) == 1
    assert entries[0]["total_trades"] == 2
    assert entries[0]["verdict"] == "RADAR_OOS_INSUFFICIENT_EVIDENCE"
    assert entries[0]["candidate_gate"] == "INSUFFICIENT_INDEPENDENT_OOS"
    assert (
        absorber.structured_record(entries[0])["promotion_decision"]
        == "accumulate_independent_oos"
    )


def test_real_state_plans_one_frozen_parent_fold():
    observer.LEDGER = str(HERE)
    observer.DATA_COVERAGE_STATE = str(
        HERE / "bnb_data_coverage_state.json"
    )
    observer.l02_resource_gate = lambda required_capability="": (
        True,
        {"gate": "fixture_pass", "required_capability": required_capability},
    )
    candidate = observer.bnb_strategy_family_radar_candidate()
    assert candidate
    assert candidate["radar_stage"] == "temporal_robustness"
    assert candidate["timerange"] == "20250601-20250901"
    assert len(candidate["parameter_sets"]) == 1
    gate = candidate["evidence_gate"]
    assert gate["frozen_parent"] is True
    assert gate["validation_semantics"] == (
        "HISTORICAL_TEMPORAL_DIAGNOSTIC_NOT_OOS"
    )
    task = observer.build_task(
        candidate["candidate"],
        observer.HANDLER_MAP[candidate["candidate"]],
        "20260629",
        market_context={},
        candidate=candidate,
    )
    valid, errors = observer.validate_regime_adx_task(task)
    assert valid, errors
    params = task["params"]
    assert params["research_axis"] == (
        "strategy_family_temporal_robustness_v1"
    )
    assert params["research_only"] is True
    assert params["live_forbidden"] is True
    assert params["deploy_forbidden"] is True
    assert params["dry_run_forbidden"] is True


def test_temporal_aggregate_never_opens_hard_gates():
    rows = []
    samples = [
        ("temporal_20250601_20250901", 14, 4.0, 1.20, 3.0, "PASS"),
        ("temporal_20250901_20251201", 13, 3.0, 1.15, 2.0, "PASS"),
        ("temporal_20251201_20260301", 15, 2.5, 1.10, 1.5, "PASS"),
        ("temporal_20260301_20260601", 12, -1.0, 0.95, -2.0, "FAIL"),
    ]
    for line, (fold, trades, net, pf, stressed, verdict) in enumerate(
        samples, 1
    ):
        rows.append({
            "research_axis": "strategy_family_temporal_robustness_v1",
            "parent_fingerprint": "a" * 64,
            "temporal_fold_id": fold,
            "radar_window_id": fold,
            "parameter_set_id": fold,
            "evidence_index_line": line,
            "total_trades": trades,
            "net_pnl": net,
            "profit_factor": pf,
            "net_after_fee_slippage_stress": stressed,
            "verdict": f"TEMPORAL_WINDOW_{verdict}",
            "timerange": fold.removeprefix("temporal_").replace("_", "-"),
        })
    state = absorber.temporal_robustness_summary(rows)
    assert state["completed_folds"] == 4
    assert state["pass_folds"] == 3
    assert state["total_trades"] == 54
    assert state["verified_positive"] == 0
    assert state["forward_candidate"] == 0
    assert state["live_small_readiness"] == "NOT_READY"


if __name__ == "__main__":
    test_real_oos_is_insufficient()
    test_real_state_plans_one_frozen_parent_fold()
    test_temporal_aggregate_never_opens_hard_gates()
    print("bnb_validation_leap_tests=PASS")
