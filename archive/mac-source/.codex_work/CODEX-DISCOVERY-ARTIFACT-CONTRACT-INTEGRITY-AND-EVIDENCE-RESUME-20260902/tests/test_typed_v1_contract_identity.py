#!/usr/bin/env python3
"""Builder-side checks for typed-opportunity v1 contract identity parity."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
STAGE_SCRIPTS = Path(__file__).resolve().parents[1] / "10_scripts"
sys.path.insert(0, str(STAGE_SCRIPTS))

import strategy_family_candidate_engine as candidate_engine  # noqa: E402
from research_opportunity_compiler import (  # noqa: E402
    TYPED_DAG_GRAMMAR_VERSIONS,
    typed_execution_experiment_sha256,
)


FIXTURES = (
    "btc_open_interest_impulse_deleveraging_continuation_v1",
    "btc_taker_flow_imbalance_flow_persistence_v1",
)


def candidate_paths(candidate_id: str) -> tuple[Path, Path]:
    directory = ROOT / "11_packages" / "strategy_family_candidates"
    contract_path = directory / f"{candidate_id}.contract.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    return contract_path, directory / str(contract["artifact_file"])


def validate_mutation(contract_path: Path, artifact_path: Path, mutate) -> list[str]:
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        copied_contract = directory / contract_path.name
        copied_artifact = directory / artifact_path.name
        shutil.copy2(contract_path, copied_contract)
        shutil.copy2(artifact_path, copied_artifact)
        payload = json.loads(copied_contract.read_text(encoding="utf-8"))
        mutate(payload)
        copied_contract.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return candidate_engine.validate_contract(copied_contract)["validation_errors"]


def expect_failure(errors: list[str], expected: str) -> None:
    if expected not in errors:
        raise AssertionError({"expected_error": expected, "actual_errors": errors})


def main() -> int:
    if "typed_opportunity_compiler_v1" not in TYPED_DAG_GRAMMAR_VERSIONS:
        raise AssertionError("typed_opportunity_compiler_v1_missing_from_shared_contract")

    for candidate_id in FIXTURES:
        contract_path, artifact_path = candidate_paths(candidate_id)
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        expected_execution = typed_execution_experiment_sha256(
            asset_instance_sha256=contract.get("asset_instance_sha256")
            or contract.get("semantic_lineage_sha256"),
            compiler_experiment_sha256=(contract.get("mechanism_spec") or {}).get(
                "mechanism_experiment_sha256"
            ),
            mechanism_spec_sha256=contract.get("mechanism_spec_sha256"),
            development_window=(contract.get("windows") or {}).get("discovery"),
            cost_model=contract.get("cost_model") or {},
        )
        if expected_execution != contract.get("mechanism_experiment_sha256"):
            raise AssertionError({"candidate_id": candidate_id, "execution_identity": "mismatch"})
        result = candidate_engine.validate_contract(contract_path)
        if result["validation_errors"]:
            raise AssertionError(
                {"candidate_id": candidate_id, "errors": result["validation_errors"]}
            )
        semantic_errors = validate_mutation(
            contract_path,
            artifact_path,
            lambda payload: payload.__setitem__("semantic_lineage_sha256", "0" * 64),
        )
        expect_failure(semantic_errors, "typed_semantic_lineage_sha256_mismatch")

        execution_errors = validate_mutation(
            contract_path,
            artifact_path,
            lambda payload: payload.__setitem__("mechanism_experiment_sha256", "f" * 64),
        )
        expect_failure(
            execution_errors, "typed_execution_experiment_sha256_mismatch"
        )

        dag_errors = validate_mutation(
            contract_path,
            artifact_path,
            lambda payload: payload["mechanism_spec"].__setitem__(
                "typed_mechanism_dag_sha256", "a" * 64
            ),
        )
        expect_failure(dag_errors, "typed_mechanism_dag_sha256_mismatch")

    historical_invalid = (
        "bnb_open_interest_impulse_deleveraging_continuation_v1",
        "bnb_taker_flow_imbalance_flow_persistence_v1",
        "bnb_basis_dislocation_relative_value_reversion_v1",
        "bnb_positioning_flow_confirmation_positioning_confirmed_continuation_1888c4d2f7_v2",
        "bnb_flow_oi_deleveraging_exhaustion_reversal_v1",
    )
    for candidate_id in historical_invalid:
        contract_path, _ = candidate_paths(candidate_id)
        result = candidate_engine.validate_contract(contract_path)
        if not result["validation_errors"]:
            raise AssertionError({"historical_invalid_unexpectedly_accepted": candidate_id})

    print(json.dumps({"status": "PASS", "fixtures": list(FIXTURES)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
