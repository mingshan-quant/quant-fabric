"""Emit append-only integration inputs, never modify authority or Hub state."""
import ast
import json
from build_candidates import HERE, OUT, REL, SNAP, PROGRAM_ID, TRIALS, write
from artifact_rebind import sha


def finalize():
    entries = []
    for tid, _, _, _ in TRIALS:
        task = json.loads((OUT / REL / (tid + ".task.json")).read_text())
        contract = task["params"]["deterministic_validator_metadata"]
        source = json.loads((OUT / "11_packages" / contract["bundle_filename"]).read_text())["source"]
        entries.append({"candidate_id": contract["candidate_id"],
            "strategy_contract_sha256": contract["strategy_contract_sha256"],
            "execution_contract_sha256": contract["execution_contract_sha256"],
            "raw_artifact_path": source["raw_artifact_path"],
            "raw_artifact_sha256": source["raw_exchange_info_sha256"],
            "source_id": source["source_id"], "source_observed_at": source["observed_at"],
            "execution_contract": contract})
    write(HERE / "metadata-registry-entries.json", {
        "schema_version": "deterministic_validator_metadata_contract_registry_v1",
        "contract_hash_algorithm": "sha256_canonical_json_utf8_sort_keys_compact_v1",
        "entries": entries})
    index = []
    wanted = {
        "research_program_controller.py": ["branch_class", "select_trial", "build_task", "validate_program"],
        "safe_task_ingestion.py": ["validate_research_input_artifact_task", "validate_deterministic_validator_metadata_contract"],
        "deterministic_validator_metadata_artifact_producer.py": ["registry_entry_for"],
        "hypothesis_execution_gate.py": ["validate_task", "annotate_task"],
        "local_worker_client.py": ["_prepare_research_input_artifact", "_research_artifact_path_budget"],
    }
    for path in sorted(SNAP.rglob("*.py")):
        if path.name not in wanted:
            continue
        nodes = [n for n in ast.walk(ast.parse(path.read_text()))
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in wanted[path.name]]
        index.append({"hub_source": "/opt/quant-fabric/" + str(path.relative_to(SNAP)),
            "builder_snapshot": str(path.relative_to(HERE)), "sha256": sha(path.read_bytes()),
            "symbols": [{"name": n.name, "line": n.lineno, "end_line": n.end_lineno} for n in nodes]})
    write(HERE / "source-index.json", index)
    write(HERE / "evaluation-plan.json", {
        "schema": "builder_development_decision_v1", "program_id": PROGRAM_ID,
        "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
        "first_trial": "throttle12", "paired_engine_required": False,
        "controller_delta_required": False,
        "parent": {"task_id": "observer-organ-bnb_strategy_family_-btc_usdt_usd-20260915-lay074207",
            "trades": 355, "native_profit_abs": -48.43214303, "profit_factor": 0.555723,
            "complete_actual_notional_cashflow_available": False,
            "comparability": "Historical native output is not a reconciled full-cost control. No claimed exact net improvement versus parent."},
        "fixed": {"window": "20250601-20260712", "pair": "BTC/USDT:USDT", "timeframe": "1h",
            "stake_usdt": 100, "initial_balance_usdt": 10000, "leverage": 1, "max_open_trades": 1,
            "fee_per_side": 0.0005, "slippage_per_side": 0.0005, "stress_slippage_per_side": 0.001,
            "funding": "native_actual_settlements_signed", "new_market_fetch": False},
        "frozen_branch_rule": {
            "input": "canonical completed first result with complete reconciled cashflow_evidence_v1 and pinned native evidence",
            "PRICE_RISK_DOMINATES": "abs(price_pnl) > abs(funding_pnl) + fees + slippage_cost -> trend24",
            "COST_OR_CARRY_DOMINATES": "otherwise, including equality -> hold6",
            "interpretation": "Existing magnitude classifier, not a causal diagnosis; positive price pnl can select the price branch.",
            "zero_trades": "existing zero-signal review, no economic successor",
            "invalid_or_missing_cashflows": "no economic successor; existing fail-closed review",
            "both_branches": "mutually exclusive; never execute both to select a winner"},
        "required_result_fields": ["native_profit_total_abs", "price_pnl", "funding_pnl", "fees",
            "slippage_cost", "net_after_slippage", "stress_net", "open_notional", "close_notional",
            "trade_count", "profit_factor", "max_drawdown", "unknown_exit_ratio", "duration_distribution",
            "long_short_counts", "notional_hours", "valid_complete_reconciled_cashflow",
            "worker_runtime_identity", "native_execution_conformance", "canonical_result_identity"],
        "exposure_calculation": {"roundtrip_notional": "sum(open_notional + close_notional)",
            "net_bps_per_executed_notional": "10000 * net_after_slippage / roundtrip_notional; undefined if zero",
            "notional_hours": "sum(open_notional * (close_time-open_time) in hours); closed trades only, label terminal force exits",
            "warning": "Lower absolute losses, fewer trades or shorter exposure alone do not establish edge. Signal slots are not fills."},
        "promising_development_only": {"minimum_trades": 20, "net_after_slippage_strictly_positive": True,
            "stress_net_strictly_positive": True, "minimum_profit_factor": 1.05,
            "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05,
            "successor_comparison": "Report absolute and notional-normalized deltas against first. Claim improvement only if both normalized net and stress net improve without increased drawdown; otherwise mixed or rejected.",
            "not_independent_acceptance": True, "no_automatic_promotion": True},
        "termination": "After the selected successor, retire or review this bounded mechanism development. Do not sweep periods, lower costs, reopen OOS, extend the data or execute another branch.",
        "budget": {"max_charged_attempts": 3, "max_seconds_per_task": 1800, "concurrency": 1,
            "max_economic_trials": 2, "pre_execution_transport_retry_only": True,
            "all_attempts_counted_in_same_cap": True},
        "telemetry": {"builder_economic_executions": 0, "worker_claims": 0, "new_external_model_api_calls": 0,
            "new_paid_calls": 0, "new_market_source_requests": 0,
            "codex_session_tokens": "not available to this subtask; do not report total model usage as zero"}})


if __name__ == "__main__":
    finalize()
