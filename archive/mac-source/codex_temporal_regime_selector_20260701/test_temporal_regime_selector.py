import importlib.util
import json
import tempfile
from pathlib import Path


ROOT = Path(__file__).parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def temporal_state():
    return {
        "classification": "REGIME_CONCENTRATED_OR_UNSTABLE",
        "completed_folds": 4,
        "pass_folds": 2,
        "folds": [
            {
                "fold_id": "pass_1",
                "timerange": "20250601-20250901",
                "verdict": "TEMPORAL_WINDOW_PASS",
            },
            {
                "fold_id": "pass_2",
                "timerange": "20250901-20251201",
                "verdict": "TEMPORAL_WINDOW_PASS",
            },
            {
                "fold_id": "fail_1",
                "timerange": "20251201-20260301",
                "verdict": "TEMPORAL_WINDOW_FAIL",
            },
            {
                "fold_id": "fail_2",
                "timerange": "20260301-20260601",
                "verdict": "TEMPORAL_WINDOW_FAIL",
            },
        ],
    }


def exit_rows():
    rows = []
    for variant, cost, pnl, pf in (
        ("failed_slice_exit_rsi_only", "stop_loss_dominant", -13.8, 0.728),
        ("failed_slice_exit_ema_only", "exit_signal_loss_dominant", -13.6, 0.667),
        ("failed_slice_exit_ema_and_rsi", "stop_loss_dominant", -15.2, 0.731),
        ("failed_slice_exit_ema_or_rsi", "exit_signal_loss_dominant", -17.0, 0.507),
    ):
        rows.append({
            "pair": "BNB/USDT:USDT",
            "research_axis": (
                "strategy_family_radar_temporal_exit_attribution_v1"
            ),
            "source_task_id": "source-exit-task",
            "parameter_set_id": variant,
            "net_pnl": pnl,
            "profit_factor": pf,
            "cost_failure_reason": cost,
            "exit_reason_stdout_tag_stats": {
                "stop_loss": {"profit_abs": "-46.7"}
            },
        })
    return rows


def test_candidate():
    observer = load_module("observer_candidate_bridge", "observer_candidate_bridge.py")
    observer.read_json_file = lambda path, default=None: temporal_state()
    observer.l02_resource_gate = lambda required_capability=None: (
        True,
        {"gate": "pass"},
    )
    observer.recent_jsonl_records = lambda path, limit=8000: exit_rows()
    observer._radar_task_active = lambda stage, window: False

    candidate = observer.bnb_temporal_regime_selector_candidate()
    assert candidate["radar_stage"] == "temporal_regime_selector"
    assert candidate["timerange"] == "20251201-20260601"
    assert [
        row["adx_threshold"] for row in candidate["parameter_sets"]
    ] == [20, 25, 30]
    assert candidate["evidence_gate"]["frozen_exit"] is True
    assert candidate["success_gates"]["pass_fold_replay_required_before_candidate"]


def test_scheduler_next_state():
    absorber = load_module(
        "evidence_index_parameter_matrix_absorber",
        "evidence_index_parameter_matrix_absorber.py",
    )
    with tempfile.TemporaryDirectory() as tempdir:
        scheduler = Path(tempdir) / "strategy_scheduler.json"
        scheduler.write_text("{}\n")
        absorber.SCHEDULER = scheduler
        summary = {
            "timestamp": "2026-07-01T12:20:00+00:00",
            "new_entries": 0,
            "seen_results": 4,
            "negative_results": 4,
            "duplicate_summary": {},
            # Historical radar rows may still contain eligible candidates.
            # Current-stage state must use radar_effectiveness.candidate_count.
            "radar_candidate_count": 7,
            "oos_insufficient_count": 0,
            "radar_effectiveness": {
                "stage": "temporal_exit_attribution",
                "window_id": "temporal_exit_attribution_20251201-20260601",
                "candidate_count": 0,
                "probe_present": True,
            },
            "temporal_robustness": temporal_state(),
        }
        absorber.update_scheduler(summary)
        updated = json.loads(scheduler.read_text())
        next_experiment = updated["bnb_complete_status"]["next_experiment"]
        assert next_experiment["type"] == "temporal_regime_selector"
        assert next_experiment["state"] == "READY"
        assert updated["bnb_complete_status"]["verified_positive"] == 0
        assert updated["bnb_complete_status"]["forward_candidate"] == 0
        assert (
            updated["bnb_complete_status"]["live_small_readiness"]
            == "NOT_READY"
        )


if __name__ == "__main__":
    test_candidate()
    test_scheduler_next_state()
    print("temporal_regime_selector tests: PASS")
