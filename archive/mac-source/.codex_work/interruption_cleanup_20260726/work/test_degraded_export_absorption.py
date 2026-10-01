#!/usr/bin/env python3
"""Regression checks for canonical economic/operational status separation."""

import sys
import types
from pathlib import Path

identity_module = types.ModuleType("research_identity_v7")
identity_module.research_identity = lambda task: {}
sys.modules.setdefault("research_identity_v7", identity_module)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "final"))

from evidence_index_bnb_min_backtest_absorber import (
    apply_engine_completion_proof,
    candidate_gate_evaluation,
    engine_execution_evaluation,
)


structured = {
    "total_trades": 11,
    "result_file": "C:/run/backtest-result-2026-07-26_14-01-15.zip",
    "export_file_hash": "export-sha",
}
document = {
    "status_ok": False,
    "result_status": "failed",
    "backtest_result_file": structured["result_file"],
    "backtest_command": {
        "returncode": 1,
        "timeout": False,
        "stderr": """
          store_backtest_results(
          market_change_data.reset_index().to_feather(
          from pyarrow import _feather
          ImportError: DLL load failed while importing _feather
        """,
    },
    "feature_sidecar_consumption_proof": {
        "required": True,
        "environment_injected": True,
        "successful_backtest_proves_strategy_path_consumed": False,
    },
}

evaluation = engine_execution_evaluation(document, structured)
assert evaluation["eligible"] is True, evaluation
assert evaluation["degraded_success"] is True, evaluation
assert evaluation["post_export_ancillary_failure"] is True, evaluation
projected = apply_engine_completion_proof(document, evaluation)
proof = projected["feature_sidecar_consumption_proof"]
assert proof["successful_backtest_proves_strategy_path_consumed"] is True, proof
assert document["feature_sidecar_consumption_proof"][
    "successful_backtest_proves_strategy_path_consumed"
] is False

gate = candidate_gate_evaluation(
    {
        "total_trades": 11,
        "profit_total_abs": -1,
        "profit_factor": 0.5,
        "max_drawdown": 0.01,
        "exit_reason_unknown_ratio": 0,
        "input_dataset_sha256": "a" * 64,
    },
    {
        "candidate_id": "test_candidate",
        "task_family": "asset_strategy_family_artifact_v1",
        "feature_sidecars": [{"kind": "test"}],
        "success_gates": {
            "minimum_trades": 1,
            "minimum_profit_factor": 0,
            "minimum_net_pnl": -2,
            "minimum_slippage_stress_net": -2,
            "maximum_drawdown": 1,
            "maximum_unknown_exit_ratio": 1,
        },
    },
    -1,
    {"passed": True},
    proof,
)
assert gate["checks"]["feature_sidecar_consumed"] is True, gate

generic_failure = {
    **document,
    "backtest_command": {
        "returncode": 1,
        "timeout": False,
        "stderr": "strategy raised before export",
    },
}
rejected = engine_execution_evaluation(generic_failure, structured)
assert rejected["eligible"] is False, rejected
assert "engine_returncode_nonzero" in rejected["reasons"], rejected

print("PASS: degraded post-export failure is economic evidence with operational warning")
