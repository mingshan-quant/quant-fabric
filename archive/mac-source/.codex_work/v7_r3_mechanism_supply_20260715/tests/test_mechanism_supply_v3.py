#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path


WORK = Path(__file__).resolve().parents[1]
STAGING = WORK / "staging"
SNAPSHOT = WORK / "remote_snapshot"
sys.path.insert(0, str(STAGING))


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    with tempfile.TemporaryDirectory(prefix="qf-mechanism-v3-") as raw:
        root = Path(raw)
        os.environ["QF_ROOT"] = str(root)
        import strategy_family_proposer as proposer
        import strategy_family_candidate_engine as candidate_engine
        import strategy_research_frontend as frontend
        import research_identity_v7 as identity
        import hypothesis_execution_gate as hypothesis_gate
        import safe_task_ingestion as safe_ingestion

        state = json.loads(
            (SNAPSHOT / "strategy_family_candidate_state.json").read_text(encoding="utf-8")
        )
        catalog = json.loads(
            (SNAPSHOT / "strategy_family_recipe_catalog.json").read_text(encoding="utf-8")
        )
        write_json(root / "14_ledgers" / "strategy_family_candidate_state.json", state)
        write_json(root / "14_ledgers" / "multi_asset_factory_state_v7.json", {
            "research_input_state": {
                "bnb_ohlcv_1h": {"ready": True},
                "cross_asset_ohlcv_1h": {"ready": True},
            }
        })
        (root / "14_ledgers" / "failure_patterns.jsonl").write_text("", encoding="utf-8")

        residual = next(
            row for row in state["candidates"]
            if row["candidate_id"] == "bnb_cross_asset_residual_momentum_v1"
        )
        declared = set(residual["feature_tags"])
        inferred = proposer.inferred_feature_tags(residual)
        check(declared <= inferred, (declared, inferred))
        check("long_only" not in inferred, inferred)

        memory = proposer.build_failure_memory(
            state,
            scheduler={},
            radar={},
            trial_state={
                "state_fingerprint": "trial-fixture",
                "source_record_count": 534,
                "unique_experiment_count": 127,
                "max_observed_window_end": "20260709",
            },
        )
        market_state = {
            "research_input_state": {
                "bnb_ohlcv_1h": {"ready": True},
                "cross_asset_ohlcv_1h": {"ready": True},
            }
        }
        selected, scored = proposer.select_blueprint(
            memory, state, catalog, market_state=market_state
        )
        check(selected is not None, scored)
        check(selected["candidate_id"] == "bnb_cross_asset_residual_reversal_v1", selected)
        check(selected["generated_by"] == "strategy_family_proposer_v3", selected)
        check(selected["orthogonality_score"] >= proposer.MIN_ORTHOGONALITY, selected)
        v3_rows = [row for row in scored if row["generated_by"] == "strategy_family_proposer_v3"]
        check(len(v3_rows) == 3, len(v3_rows))
        check(len({row["semantic_lineage_sha256"] for row in v3_rows}) == 3, v3_rows)

        renamed = dict(selected)
        renamed["candidate_id"] = "renamed_same_mechanism"
        same_prior = {
            "feature_tags": selected["feature_tags"],
            "mechanism_dimensions": selected["mechanism_dimensions"],
        }
        check(proposer.semantic_orthogonality(renamed, same_prior) == 0.0, renamed)

        recipe = proposer.recipe_from_blueprint(selected, memory)
        source = frontend.render_mechanism_composition_v3(recipe)
        compile(source, recipe["artifact_file"], "exec")
        check(f"class {recipe['strategy_class']}" in source, recipe["strategy_class"])
        source_bytes = frontend.canonical_source(source)
        artifact_sha = hashlib.sha256(source_bytes).hexdigest()
        candidate_dir = root / "11_packages" / "strategy_family_candidates"
        candidate_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = candidate_dir / recipe["artifact_file"]
        artifact_path.write_bytes(source_bytes)
        contract = frontend.contract_for(recipe, artifact_sha)
        contract_path = candidate_dir / f"{recipe['candidate_id']}.contract.json"
        write_json(contract_path, contract)
        validated = candidate_engine.validate_contract(contract_path)
        check(validated["loadable_contract"], validated["validation_errors"])

        ledgers = root / "14_ledgers"
        for name in ("tasks.jsonl", "results.jsonl", "structured_backtest_results.jsonl"):
            (ledgers / name).touch()
        worker_source = root / "11_packages/local-worker-client_windows_v1/local_worker_client.py"
        worker_source.parent.mkdir(parents=True, exist_ok=True)
        worker_source.write_text("class LocalWorker: pass\n", encoding="utf-8")
        contract_sha = hashlib.sha256(contract_path.read_bytes()).hexdigest()
        params = {
            "task_family": "bnb_strategy_family_artifact_v1",
            "strategy": recipe["strategy_class"],
            "strategy_class": recipe["strategy_class"],
            "strategy_file_content": source_bytes.decode("utf-8"),
            "strategy_file_sha256": artifact_sha,
            "strategy_contract_sha256": contract_sha,
            "artifact_deploy_scope": "ephemeral_research_only",
            "candidate_id": recipe["candidate_id"],
            "candidate_stage": "discovery",
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "data_pairs": recipe["data_pairs"],
            "informative_pairs": recipe["informative_pairs"],
            "timeframe": "1h",
            "timerange": contract["windows"]["discovery"],
            "market_type": "futures",
            "trading_mode": "futures",
            "backtest_cache_policy": "none",
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
        }
        for key in (
            "generated_by", "hypothesis_id", "single_innovation", "economic_mechanism",
            "expected_regime", "baseline_lineage_sha256", "feature_tags",
            "orthogonality_score", "source_gaps", "source_cluster_ids",
            "parent_failure_memory_fingerprint", "knowledge_cutoff", "oos_seal",
            "trial_budget", "sealed_oos_id", "cost_model", "mechanism_spec_sha256",
            "mechanism_grammar_version", "semantic_lineage_sha256",
            "mechanism_lineage_id", "mechanism_experiment_sha256",
        ):
            params[key] = contract.get(key)
        task = {
            "task_id": "v3-schema-fixture",
            "task_type": "freqtrade_min_backtest",
            "target_node": "local-02",
            "require_worker_version": "V1.1.23.34",
            "required_capabilities": ["informative_pair_data_bridge_v1123_34"],
            "params": params,
        }
        pre_emit = hypothesis_gate.annotate_task(task)
        check(pre_emit["status"] == "PASS", pre_emit)
        safe_ingestion.validate_strategy_family_artifact_task(task)
        check(
            task["params"]["research_identity_v7"]["mechanism_identity_source"]
            == "validated_semantic_lineage_sha256",
            task["params"]["research_identity_v7"],
        )

        tampered = dict(recipe)
        tampered["feature_tags"] = list(recipe["feature_tags"]) + ["renamed_noise"]
        try:
            frontend.render_mechanism_composition_v3(tampered)
        except ValueError as exc:
            check(str(exc) == "mechanism_feature_tags_mismatch", exc)
        else:
            raise AssertionError("tampered feature tags were accepted")

        failure = {
            "event": "failure_pattern_observed",
            "pattern_id": "reviewed-space-fixture",
            "memory_fingerprint": "memory-fixture",
        }
        check(proposer.append_failure_once(failure) is True, "first failure was not appended")
        check(proposer.append_failure_once(failure) is False, "duplicate failure was appended")
        lines = (root / "14_ledgers" / "failure_patterns.jsonl").read_text().splitlines()
        check(len(lines) == 1, lines)

        task = {
            "task_id": "identity-fixture",
            "task_type": "freqtrade_structured_backtest",
            "params": {
                "research_only": True,
                "pair": "BNB/USDT:USDT",
                "market_type": "futures",
                "strategy": recipe["strategy_class"],
                "strategy_file_sha256": artifact_sha,
                "timerange": contract["windows"]["discovery"],
                "economic_mechanism": recipe["economic_mechanism"],
                "single_innovation": recipe["single_innovation"],
                "semantic_lineage_sha256": recipe["semantic_lineage_sha256"],
                "mechanism_lineage_id": recipe["mechanism_lineage_id"],
            },
        }
        research_identity = identity.research_identity(task)
        check(
            research_identity["mechanism_lineage_id"] == recipe["mechanism_lineage_id"],
            research_identity,
        )
        check(
            research_identity["mechanism_identity_source"]
            == "validated_semantic_lineage_sha256",
            research_identity,
        )

        print(json.dumps({
            "status": "PASS",
            "selected_candidate": recipe["candidate_id"],
            "semantic_lineage_sha256": recipe["semantic_lineage_sha256"],
            "orthogonality_score": recipe["orthogonality_score"],
            "reviewed_v3_compositions": len(v3_rows),
            "contract_loadable": True,
            "failure_dedup": True,
            "pre_emit_and_ingestion_schema": "PASS",
            "identity_source": research_identity["mechanism_identity_source"],
        }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
