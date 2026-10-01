"""Regression tests for bounded deterministic-metadata recovery projection."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
ENGINE = Path(__file__).with_name("strategy_family_candidate_engine.py")
sys.path.insert(0, str(ROOT / "10_scripts"))

spec = importlib.util.spec_from_file_location("candidate_engine", ENGINE)
assert spec and spec.loader
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


def candidate_state() -> dict:
    for candidate in engine.build_state().get("candidates", []):
        if candidate.get("candidate_id") == "cross_asset_funding_oi_price_divergence_reversal_v1":
            return candidate
    raise AssertionError("N1 candidate absent")


def main() -> int:
    source = {
        "task_id": "projection-fixture",
        "params": {
            "candidate_id": "candidate-a",
            "candidate_stage": "discovery",
            "deterministic_validator_metadata": {
                "candidate_id": "candidate-a",
                "strategy_contract_sha256": "a" * 64,
                "execution_contract_sha256": "b" * 64,
                "execution_contract_revision": "2",
                "implementation_release": "V1.1.23.84",
                "bundle_sha256": "c" * 64,
                "raw_exchange_info_sha256": "d" * 64,
                "unexpected_untrusted_value": "must-not-project",
            },
        },
    }
    projection = engine.task_attempt_projection(source)
    metadata = projection["params"].get("deterministic_validator_metadata")
    assert metadata and metadata["execution_contract_sha256"] == "b" * 64
    assert "unexpected_untrusted_value" not in metadata

    state = candidate_state()
    assert state.get("stage") == "DISCOVERY_RETRY_READY_WITH_OFFLINE_METADATA_CONTRACT_REVISION", state
    assert state.get("dispatch_ready") is True, state
    assert state.get("previous_execution_contract_sha256") == "91a6804c9c7645bd661f28bddd38c4247ce5aad764c0ab7798bb52e975e6de20", state
    assert state.get("metadata_execution_contract_sha256") == "7243ebcc7313f9e431cfa4132d9ef70cf8dd5fc32388eb0aa1ede863185636dd", state

    current = engine.lookup_deterministic_validator_metadata_contract(
        "cross_asset_funding_oi_price_divergence_reversal_v1",
        "aae42d5a0a888ef9d54a3c7aaad06d2ec2e9dd5b1b1281026ceaeb1fa3af4a40",
    )
    same_contract_task = {
        "params": {
            "candidate_id": "cross_asset_funding_oi_price_divergence_reversal_v1",
            "strategy_contract_sha256": "aae42d5a0a888ef9d54a3c7aaad06d2ec2e9dd5b1b1281026ceaeb1fa3af4a40",
            "deterministic_validator_metadata": {
                "execution_contract_sha256": current["execution_contract_sha256"],
            },
        }
    }
    assert engine.metadata_contract_revision_available(same_contract_task) is False
    assert engine.market_metadata_wait_state(same_contract_task)["dispatch_ready"] is False

    print(json.dumps({
        "projection_is_minimal": True,
        "changed_contract_reopens_once": True,
        "same_contract_stays_bounded": True,
        "status": "pass",
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
