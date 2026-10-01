#!/usr/bin/env python3
from __future__ import annotations

import copy
import importlib.util
import json
import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from deterministic_hypothesis_dsl import (
    ContractError,
    render_strategy_source,
    stable_hash,
    validate_execution_contract,
)


ROOT = Path(__file__).resolve().parent
REGISTRY = ROOT / "research_mechanism_registry_v1.json"


def must_fail(contract: dict, expected: str) -> None:
    try:
        validate_execution_contract(contract)
    except ContractError as exc:
        assert expected in str(exc), (expected, str(exc))
    else:
        raise AssertionError(f"contract unexpectedly passed: {expected}")


def load_contract() -> dict:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    alpha = registry["alphas"]["funding_oi_price_divergence"]
    assert stable_hash(alpha["admission_contract"]) == alpha["admission_contract_sha256"]
    assert stable_hash(alpha["builder_translation_contract"]) == alpha[
        "builder_translation_contract_sha256"
    ]
    return alpha["execution_contract"]


def import_generated(source: str):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "CrossAssetFundingOiPriceDivergenceReversalV1.py"
        path.write_text(source, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("generated_n1", path)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        return module.CrossAssetFundingOiPriceDivergenceReversalV1


def synthetic_frame(length: int = 320) -> tuple[pd.DataFrame, dict]:
    dates = pd.date_range("2026-01-01", periods=length, freq="1h", tz="UTC")
    index = np.arange(length, dtype=float)
    mark = 700.0 - index * 0.18 + np.sin(index / 8.0) * 0.2
    funding = 0.000012 + np.sin(index / 7.0) * 0.000002
    funding[259] = 0.00012
    frame = pd.DataFrame(
        {
            "date": dates,
            "open": mark + 0.1,
            "high": mark + 0.5,
            "low": mark - 0.5,
            "close": mark,
            "volume": np.full(length, 1000.0),
            "funding_open": funding,
            "mark_close": mark,
        }
    )
    records = [
        {
            "timestamp_ms": int(timestamp.value // 1_000_000),
            "sum_open_interest_value": 1_000_000.0 + position * 2500.0,
        }
        for position, timestamp in enumerate(dates)
    ]
    return frame, {"records": records}


def run_strategy(strategy_class, frame: pd.DataFrame, sidecar: dict) -> pd.DataFrame:
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as handle:
        json.dump(sidecar, handle)
        handle.flush()
        previous = os.environ.get("QF_RESEARCH_FEATURE_SIDECAR")
        os.environ["QF_RESEARCH_FEATURE_SIDECAR"] = handle.name
        try:
            strategy = object.__new__(strategy_class)
            result = strategy.populate_indicators(frame.copy(), {})
            result = strategy.populate_entry_trend(result, {})
            result = strategy.populate_exit_trend(result, {})
            return result
        finally:
            if previous is None:
                os.environ.pop("QF_RESEARCH_FEATURE_SIDECAR", None)
            else:
                os.environ["QF_RESEARCH_FEATURE_SIDECAR"] = previous


def main() -> None:
    contract = load_contract()
    normalized = validate_execution_contract(contract)
    source = render_strategy_source(
        "CrossAssetFundingOiPriceDivergenceReversalV1", normalized
    )
    assert source == render_strategy_source(
        "CrossAssetFundingOiPriceDivergenceReversalV1", normalized
    )
    assert "eval(" not in source
    assert "shift(-" not in source
    compile(source, "generated_n1.py", "exec")

    invalid = copy.deepcopy(contract)
    invalid["features"][0]["source"]["lag_buckets"] = 0
    must_fail(invalid, "lag_buckets_out_of_range")

    invalid = copy.deepcopy(contract)
    invalid["features"][1]["transforms"][0]["baseline_lag"] = 0
    must_fail(invalid, "rolling_z_baseline_must_be_prior")

    invalid = copy.deepcopy(contract)
    invalid["features"][1]["transforms"][0]["op"] = "arbitrary_python"
    must_fail(invalid, "op_not_allowed")

    invalid = copy.deepcopy(contract)
    invalid["runtime_inputs"]["sidecar_fields"] = []
    must_fail(invalid, "sidecar_field_undeclared")

    invalid = copy.deepcopy(contract)
    invalid["signals"]["enter_short"]["arg"]["args"][0]["feature"] = "future_profit"
    must_fail(invalid, "expression_feature_unknown")

    strategy_class = import_generated(source)
    frame, sidecar = synthetic_frame()
    baseline = run_strategy(strategy_class, frame, sidecar)
    assert int(baseline["enter_short"].sum()) >= 1

    boundary = 280
    mutated_frame = frame.copy()
    mutated_frame.loc[boundary:, "funding_open"] = 10.0
    mutated_frame.loc[boundary:, "mark_close"] = 1.0
    mutated_sidecar = copy.deepcopy(sidecar)
    for record in mutated_sidecar["records"][boundary:]:
        record["sum_open_interest_value"] = 1.0
    mutated = run_strategy(strategy_class, mutated_frame, mutated_sidecar)
    columns = [
        "funding_value",
        "funding_z",
        "oi_change_12",
        "price_momentum_6",
        "enter_short",
        "exit_short",
    ]
    pd.testing.assert_frame_equal(
        baseline.loc[: boundary - 1, columns],
        mutated.loc[: boundary - 1, columns],
        check_exact=True,
    )

    bad_sidecar = copy.deepcopy(sidecar)
    for record in bad_sidecar["records"]:
        record["timestamp_ms"] += 30 * 60 * 1000
    try:
        run_strategy(strategy_class, frame, bad_sidecar)
    except ValueError as exc:
        assert "feature_sidecar_field_unmatched" in str(exc)
    else:
        raise AssertionError("timestamp-misaligned sidecar unexpectedly passed")

    print(
        json.dumps(
            {
                "status": "PASS",
                "execution_contract_sha256": stable_hash(normalized),
                "generated_source_sha256": __import__("hashlib").sha256(
                    source.encode("utf-8")
                ).hexdigest(),
                "entry_count": int(baseline["enter_short"].sum()),
                "future_mutation_boundary": boundary,
                "past_rows_unchanged": True,
                "timestamp_misalignment_failed_closed": True,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
