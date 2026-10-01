#!/usr/bin/env python3
"""Isolated contract smoke for the V7 microstructure memory leap."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse


WORK_ROOT = Path(tempfile.mkdtemp(prefix="qf-v7-microstructure-test-"))
os.environ["QF_ROOT"] = str(WORK_ROOT)
os.environ["V7_NOW"] = "2026-07-19T00:00:00+00:00"

import strategy_family_proposer as proposer  # noqa: E402
import strategy_research_frontend as frontend  # noqa: E402
import v7_market_opportunity_engine as engine  # noqa: E402
import evidence_index_bnb_min_backtest_absorber as absorber  # noqa: E402


def fake_microstructure_fetch(url: str, timeout: int = 12) -> list[dict]:
    del timeout
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    start_ms = int(query["startTime"][0])
    end_ms = int(query["endTime"][0])
    limit = int(query.get("limit", ["500"])[0])
    step_ms = 3_600_000
    timestamp_ms = ((start_ms + step_ms - 1) // step_ms) * step_ms
    rows = []
    while timestamp_ms <= end_ms and len(rows) < limit:
        if parsed.path.endswith("/openInterestHist"):
            row = {
                "timestamp": timestamp_ms,
                "sumOpenInterest": "1000.0",
                "sumOpenInterestValue": "500000.0",
            }
        elif parsed.path.endswith("/takerlongshortRatio"):
            row = {
                "timestamp": timestamp_ms,
                "buySellRatio": "1.05",
                "buyVol": "105.0",
                "sellVol": "100.0",
            }
        elif parsed.path.endswith("/basis"):
            row = {
                "timestamp": timestamp_ms,
                "indexPrice": "600.0",
                "futuresPrice": "600.1",
                "basis": "0.1",
                "basisRate": "0.000166",
                "annualizedBasisRate": "0.0145",
                "contractType": "PERPETUAL",
            }
        else:
            raise AssertionError(f"unexpected endpoint: {parsed.path}")
        rows.append(row)
        timestamp_ms += step_ms
    return rows


def test_microstructure_append_and_dedup() -> dict:
    now = datetime(2026, 7, 19, tzinfo=timezone.utc)
    engine.fetch_json = fake_microstructure_fetch
    first = engine.refresh_microstructure_history(now, write=True, force=True)
    assert first["append_count"] > 6000
    assert first["all_assets_historical_input_ready"] is True
    second = engine.refresh_microstructure_history(now, write=True, force=True)
    assert second["append_count"] == 0
    rows = engine.existing_microstructure_rows()
    ids = [row["observation_id"] for row in rows]
    assert len(ids) == len(set(ids))
    for line in engine.MICROSTRUCTURE_LEDGER_PATH.read_text(
        encoding="utf-8"
    ).splitlines():
        json.loads(line)
    return {
        "first_append_count": first["append_count"],
        "second_append_count": second["append_count"],
        "total_rows": len(rows),
        "all_assets_historical_input_ready": first[
            "all_assets_historical_input_ready"
        ],
    }


def test_no_write_is_side_effect_free() -> dict:
    read_only_root = WORK_ROOT / "read-only"
    engine.MICROSTRUCTURE_LEDGER_PATH = read_only_root / "ledger.jsonl"
    engine.MICROSTRUCTURE_STATE_PATH = read_only_root / "state.json"
    engine.MICROSTRUCTURE_LOCK_PATH = read_only_root / ".lock"
    state = engine.refresh_microstructure_history(
        datetime(2026, 7, 19, tzinfo=timezone.utc),
        write=False,
        force=True,
    )
    assert state["write_suppressed"] is True
    assert not engine.MICROSTRUCTURE_LEDGER_PATH.exists()
    assert not engine.MICROSTRUCTURE_STATE_PATH.exists()
    assert not engine.MICROSTRUCTURE_LOCK_PATH.exists()
    return {
        "write_suppressed": state["write_suppressed"],
        "files_created": False,
    }


def test_component_cutoff_cadence() -> dict:
    cutoff_ms = int(
        datetime(2026, 7, 16, tzinfo=timezone.utc).timestamp() * 1000
    )
    funding_last_ms = int(
        datetime(2026, 7, 15, 16, tzinfo=timezone.utc).timestamp() * 1000
    )
    mark_last_ms = int(
        datetime(2026, 7, 15, 23, tzinfo=timezone.utc).timestamp() * 1000
    )
    stale_funding_ms = int(
        datetime(2026, 7, 15, 8, tzinfo=timezone.utc).timestamp() * 1000
    )
    assert engine.component_covers_research_cutoff(
        "funding", funding_last_ms, cutoff_ms
    )
    assert engine.component_covers_research_cutoff(
        "mark", mark_last_ms, cutoff_ms
    )
    assert not engine.component_covers_research_cutoff(
        "funding", stale_funding_ms, cutoff_ms
    )
    return {
        "funding_8h_lag_ready": True,
        "mark_1h_lag_ready": True,
        "funding_16h_lag_ready": False,
    }


def test_funding_blueprint_and_artifact() -> dict:
    market_state = {
        "research_input_state": {
            "bnb_ohlcv_1h": {"ready": True},
            "bnb_funding_1h": {"ready": True},
            "cross_asset_ohlcv_1h": {"ready": False},
        }
    }
    selected, scored = proposer.select_blueprint(
        {
            "terminal_candidates": [],
            "failure_clusters": [],
            "memory_fingerprint": "a" * 64,
            "knowledge_cutoff": "20260715",
        },
        {"candidates": []},
        {"recipes": []},
        market_state,
        proposer.HOT_ASSET,
    )
    funding = next(
        row
        for row in scored
        if row["mechanism_id"] == "funding_crowding_reversal_v1"
    )
    assert funding["eligible"] is True
    assert funding["data_gate_passed"] is True
    assert funding["missing_market_inputs"] == []
    assert selected and selected["mechanism_id"] == "funding_crowding_reversal_v1"
    assert {
        "pair": "BNB/USDT:USDT",
        "timeframe": "1h",
        "candle_type": "funding_rate",
    } in funding["informative_pairs"]
    recipe = proposer.recipe_from_blueprint(
        funding,
        {
            "memory_fingerprint": "a" * 64,
            "knowledge_cutoff": "20260715",
            "failure_clusters": [],
        },
    )
    source = frontend.render_mechanism_composition_v3(recipe)
    compile(source, recipe["artifact_file"], "exec")
    assert '@informative("1h", candle_type="funding_rate"' in source
    assert "ALPHA_PROFILE = 'funding_pressure'" in source
    assert "EXIT_PROFILE = 'funding_normalization'" in source
    assert 'dataframe["funding_open"].astype(float).shift(1)' in source
    return {
        "selected_mechanism": selected["mechanism_id"],
        "strategy_class": recipe["strategy_class"],
        "semantic_lineage_sha256": recipe["semantic_lineage_sha256"],
        "artifact_source_bytes": len(source.encode()),
    }


def test_component_aware_continuity_gate() -> dict:
    params = {
        "task_family": "bnb_strategy_family_artifact_v1",
        "candidate_id": "bnb_funding_crowding_reversal_v1",
        "timerange": "20250601-20260716",
        "required_market_inputs": ["bnb_ohlcv_1h", "bnb_funding_1h"],
        "informative_pairs": [
            {
                "pair": "BNB/USDT:USDT",
                "timeframe": "1h",
                "candle_type": "funding_rate",
            }
        ],
    }
    conversion = {
        "ok": True,
        "requested_window_ready": True,
    }
    stale_text = """
BNB/USDT:USDT, funding_rate, 1h, data ends at 2026-07-11 16:00:00
BNB/USDT:USDT, mark, 1h, data ends at 2026-07-11 23:00:00
Missing data fillup for BNB/USDT:USDT, 1h: before: 1248 - after: 9977 - 699.44%
"""
    document = {
        "timerange": params["timerange"],
        "data_prepare": {"conversions": [conversion]},
        "export_diagnostics": {"stderr_tail": stale_text},
    }
    stale = absorber.data_continuity_evaluation(document, params)
    assert stale["expected_sparse_funding_fill"] is True
    assert stale["checks"]["candle_continuity"] is True
    assert stale["checks"]["funding_end_fresh"] is False
    assert stale["checks"]["mark_end_fresh"] is False
    assert stale["passed"] is False
    fresh_text = stale_text.replace(
        "2026-07-11 16:00:00", "2026-07-15 16:00:00"
    ).replace("2026-07-11 23:00:00", "2026-07-15 23:00:00")
    document["export_diagnostics"]["stderr_tail"] = fresh_text
    fresh = absorber.data_continuity_evaluation(document, params)
    assert fresh["passed"] is True
    return {
        "stale_passed": stale["passed"],
        "fresh_passed": fresh["passed"],
        "expected_sparse_funding_fill": fresh[
            "expected_sparse_funding_fill"
        ],
        "semantics_version": fresh["semantics_version"],
    }


def test_continuity_precedes_economic_verdict() -> dict:
    params = {
        "task_family": "bnb_strategy_family_artifact_v1",
        "candidate_id": "bnb_funding_crowding_reversal_v1",
        "timerange": "20250601-20260716",
        "research_only": True,
        "stake_amount": 100,
        "slippage_assumption": 0.0005,
        "required_market_inputs": ["bnb_ohlcv_1h", "bnb_funding_1h"],
        "informative_pairs": [
            {
                "pair": "BNB/USDT:USDT",
                "timeframe": "1h",
                "candle_type": "funding_rate",
            }
        ],
        "success_gates": {
            "minimum_trades": 20,
            "minimum_profit_factor": 1.05,
            "minimum_net_pnl": 0,
            "minimum_slippage_stress_net": 0,
            "maximum_drawdown": 0.15,
            "maximum_unknown_exit_ratio": 0.05,
        },
    }
    structured = {
        "pair": "BNB/USDT:USDT",
        "timeframe": "1h",
        "timerange": params["timerange"],
        "total_trades": 118,
        "profit_total_abs": -5.92348115,
        "profit_factor": 0.76536,
        "max_drawdown": 0.001,
        "exit_reason_unknown_ratio": 0,
        "fee_estimate": 11.3792932,
        "cost_failure_reason": "fee_drag_or_cost_profile_exceeds_gross_edge",
    }
    stale_text = """
BNB/USDT:USDT, funding_rate, 1h, data ends at 2026-07-11 16:00:00
BNB/USDT:USDT, mark, 1h, data ends at 2026-07-11 23:00:00
Missing data fillup for BNB/USDT:USDT, 1h: before: 1248 - after: 9977 - 699.44%
"""
    document = {
        "timerange": params["timerange"],
        "data_prepare": {
            "conversions": [{"ok": True, "requested_window_ready": True}]
        },
        "export_diagnostics": {"stderr_tail": stale_text},
        "structured_backtest_result": structured,
    }
    record, _ = absorber.build_records(
        {
            "task_id": "continuity-precedence-smoke",
            "node_id": "local-02",
            "timestamp": "2026-07-19T00:00:00+00:00",
            "stored_as": "smoke.json",
            "content_sha256": "a" * 64,
            "_line_no": 1,
        },
        document,
        structured,
        "b" * 64,
        {"params": params},
    )
    assert record["verdict"] == "INCONCLUSIVE_DATA_CONTINUITY"
    assert record["evidence_gate_reason"] == "candidate_data_continuity_gate_failed"
    assert record["cost_failure_reason"] is None
    assert record["candidate_gate"]["checks"]["data_continuity"] is False
    return {
        "verdict": record["verdict"],
        "reason": record["evidence_gate_reason"],
        "economic_metrics_retained_as_diagnostics": record["profit_factor"]
        == structured["profit_factor"],
    }


def test_legacy_ohlcv_candidate_is_not_revived() -> dict:
    params = {
        "task_family": "bnb_strategy_family_artifact_v1",
        "candidate_id": "bnb_aroon_volatility_transition_v1",
        "timerange": "20250601-20260705",
        "success_gates": {
            "minimum_trades": 20,
            "minimum_profit_factor": 1.05,
            "minimum_net_pnl": 0,
            "minimum_slippage_stress_net": 0,
            "maximum_drawdown": 0.15,
            "maximum_unknown_exit_ratio": 0.05,
        },
    }
    structured = {
        "pair": "BNB/USDT:USDT",
        "timeframe": "1h",
        "timerange": params["timerange"],
        "total_trades": 24,
        "profit_total_abs": -12.98,
        "profit_factor": 0.529,
        "max_drawdown": 0.002,
        "exit_reason_unknown_ratio": 0,
    }
    document = {
        "structured_backtest_result": structured,
        "export_diagnostics": {
            "stderr_tail": (
                "Missing data fillup for BNB/USDT:USDT, 1h: "
                "before: 200 - after: 1000 - 400.0%"
            )
        },
    }
    record, _ = absorber.build_records(
        {
            "task_id": "legacy-candidate-smoke",
            "node_id": "local-02",
            "timestamp": "2026-07-19T00:00:00+00:00",
            "stored_as": "legacy.json",
            "content_sha256": "c" * 64,
            "_line_no": 1,
        },
        document,
        structured,
        "d" * 64,
        {"params": params},
    )
    assert record["data_continuity_gate"]["component_continuity_required"] is False
    assert record["data_continuity_gate"]["legacy_ohlcv_evidence_compatibility"] is True
    assert record["data_continuity_gate_passed"] is True
    assert record["verdict"] == "NEGATIVE"
    return {
        "component_continuity_required": False,
        "verdict": record["verdict"],
        "cold_candidate_not_revived": True,
    }


def test_append_only_correction_chain_selects_latest() -> dict:
    absorber.EQ.parent.mkdir(parents=True, exist_ok=True)
    absorber.append_jsonl(
        absorber.EQ,
        {
            "source_task_id": "correction-chain-smoke",
            "bnb_min_backtest_absorption_key": "old",
            "verdict_semantics_version": "candidate_gate_aware_verdict_v4",
        },
    )
    absorber.append_jsonl(
        absorber.EQ,
        {
            "source_task_id": "correction-chain-smoke",
            "bnb_min_backtest_absorption_key": "new",
            "supersedes_bnb_min_backtest_absorption_key": "old",
            "verdict_semantics_version": absorber.VERDICT_SEMANTICS_VERSION,
        },
    )
    latest = absorber.latest_eq_records_by_task()["correction-chain-smoke"]
    assert latest["bnb_min_backtest_absorption_key"] == "new"
    assert latest["supersedes_bnb_min_backtest_absorption_key"] == "old"
    return {
        "latest_key": "new",
        "supersedes": "old",
        "append_only": True,
    }


def main() -> int:
    result = {
        "microstructure": test_microstructure_append_and_dedup(),
        "no_write": test_no_write_is_side_effect_free(),
        "component_cutoff": test_component_cutoff_cadence(),
        "funding_blueprint": test_funding_blueprint_and_artifact(),
        "component_continuity": test_component_aware_continuity_gate(),
        "continuity_precedence": test_continuity_precedes_economic_verdict(),
        "legacy_candidate_compatibility": (
            test_legacy_ohlcv_candidate_is_not_revived()
        ),
        "correction_chain": test_append_only_correction_chain_selects_latest(),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
