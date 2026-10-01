#!/usr/bin/env python3
"""Regression checks for the V7 open research frontier delivery."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import research_opportunity_compiler as compiler
import strategy_family_candidate_engine as candidate_engine
import strategy_family_proposer as proposer
import strategy_research_frontend as frontend


def main() -> int:
    staging = Path(__file__).resolve().parent
    opportunity = compiler.refresh(write=False)
    selected_cards = [
        row for row in opportunity["cards"] if row.get("selected")
    ]
    assert len(selected_cards) == 1
    card = selected_cards[0]
    assert opportunity["sealed_oos_read"] is False
    assert card["experiment_type"] == "MECHANISM"
    assert all(row["economic_reject"] for row in card["parent_failure_proof"])
    assert card["family_trial_count"] < card["family_trial_budget"]

    state_path = staging / "research_opportunity_compiler_state.json"
    state_path.write_text(
        json.dumps(opportunity, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    proposer.OPPORTUNITY_COMPILER_STATE = state_path
    frontend.LEDGERS = staging
    frontend_state = frontend.refresh(dry_run=True)
    recipe = frontend_state["hypothesis_governor"]["selected_recipe"]
    assert frontend_state["materialization"]["status"] == "DRY_RUN_READY"
    assert frontend_state["materialization"]["validation"]["passed"] is True
    assert (
        frontend_state["materialization"]["validation"]["freqtrade_detection_source"]
        == "list_strategies_one_column"
    )

    source = frontend.render_mechanism_composition_v3(recipe)
    with tempfile.TemporaryDirectory(prefix="qf-frontier-contract-") as raw:
        root = Path(raw)
        artifact = root / recipe["artifact_file"]
        artifact.write_text(source.rstrip() + "\n", encoding="utf-8")
        artifact_sha = frontend.sha256_file(artifact)
        contract = frontend.contract_for(recipe, artifact_sha)
        contract_path = root / f"{recipe['candidate_id']}.contract.json"
        contract_path.write_text(
            json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        valid = candidate_engine.validate_contract(contract_path)
        assert valid["loadable_contract"], valid["validation_errors"]

        contract["mechanism_family_lineage_sha256"] = "0" * 64
        contract_path.write_text(
            json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        invalid = candidate_engine.validate_contract(contract_path)
        assert not invalid["loadable_contract"]
        assert (
            "typed_mechanism_family_lineage_sha256_mismatch"
            in invalid["validation_errors"]
        )

    print(json.dumps({
        "status": "PASS",
        "candidate_id": card["candidate_id"],
        "mechanism_family_lineage_sha256": card[
            "mechanism_family_lineage_sha256"
        ],
        "positive_contract_validation": True,
        "tampered_family_identity_rejected": True,
        "sealed_oos_read": False,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
