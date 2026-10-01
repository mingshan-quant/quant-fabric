#!/usr/bin/env python3

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


WORK = Path(__file__).resolve().parent
TEMP_ROOT = tempfile.TemporaryDirectory(prefix="qf-v7-asset-test-")
os.environ["QF_ROOT"] = TEMP_ROOT.name
sys.path.insert(0, str(WORK))

import evidence_index_bnb_min_backtest_absorber as absorber
import bnb_factory_state_v2 as factory_state
import safe_task_ingestion as safe_ingestion
import strategy_family_candidate_engine as candidate_engine
import strategy_family_proposer as proposer
import strategy_research_frontend as frontend


def stable_hash(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


class V7AssetResearchSupplyTest(unittest.TestCase):
    def setUp(self):
        self.market = {
            "asset_roles": {
                "BNB/USDT:USDT": {
                    "role": "HOT_ALPHA",
                    "identity": {"identity_ok": True},
                    "data_coverage": {"requested_window_ready": True},
                    "evidence_profile": {"eq_rows_bounded": 50},
                    "role_score": 70,
                },
                "BTC/USDT:USDT": {
                    "role": "WARM_CHALLENGER",
                    "identity": {"identity_ok": True},
                    "data_coverage": {"requested_window_ready": True},
                    "evidence_profile": {
                        "eq_rows_bounded": 0,
                        "independent_rows_bounded": 0,
                    },
                    "role_score": 30,
                },
                "ETH/USDT:USDT": {
                    "role": "WARM_CHALLENGER",
                    "identity": {"identity_ok": True},
                    "data_coverage": {"requested_window_ready": True},
                    "evidence_profile": {
                        "eq_rows_bounded": 0,
                        "independent_rows_bounded": 0,
                    },
                    "role_score": 30,
                },
            },
            "research_input_state": {
                "bnb_ohlcv_1h": {"ready": True},
                "btc_ohlcv_1h": {"ready": True},
                "eth_ohlcv_1h": {"ready": True},
                "cross_asset_ohlcv_1h": {"ready": True},
            },
        }
        self.candidate_state = {
            "candidates": [
                {
                    "candidate_id": "bnb_semivariance_shock_reversal_v1",
                    "hot_asset": "BNB/USDT:USDT",
                    "stage": "OOS_SEALED_WAIT_FOR_WINDOW",
                    "loadable_contract": True,
                }
            ],
            "hard_gates": {
                "verified_positive": 0,
                "forward_candidate": 0,
                "live_small_readiness": "NOT_READY",
            },
        }

    def test_selects_warm_asset_without_changing_hot_role(self):
        selected = proposer.select_research_asset(
            self.market, self.candidate_state
        )
        self.assertEqual(selected, "BTC/USDT:USDT")
        self.assertEqual(
            self.market["asset_roles"]["BNB/USDT:USDT"]["role"], "HOT_ALPHA"
        )

    def test_compiles_only_reviewed_asset_native_blueprints(self):
        rows = proposer.mechanism_blueprints(
            self.market, "BTC/USDT:USDT"
        )
        self.assertEqual(
            {row["candidate_id"] for row in rows},
            {
                "btc_realized_volatility_persistence_v1",
                "btc_candle_pressure_reversal_v1",
            },
        )
        self.assertTrue(
            all(row["execution_asset"] == "BTC/USDT:USDT" for row in rows)
        )
        self.assertTrue(
            all(
                row["evidence_independence_class"]
                == "ASSET_TRANSFER_REPLICATION_NOT_NEW_MECHANISM"
                for row in rows
            )
        )

    def test_materialized_btc_contract_is_loadable_and_hash_pinned(self):
        blueprint = proposer.mechanism_blueprints(
            self.market, "BTC/USDT:USDT"
        )[0]
        blueprint["orthogonality_score"] = 1.0
        blueprint["covered_gaps"] = [
            "MECHANISM_NOT_PROBED:realized_volatility_persistence_v1"
        ]
        memory = {
            "memory_fingerprint": "a" * 64,
            "knowledge_cutoff": "20260712",
            "failure_clusters": [],
        }
        recipe = proposer.recipe_from_blueprint(blueprint, memory)
        source = frontend.render_mechanism_spec_v2(recipe)
        self.assertIn(
            "class BTCRealizedVolatilityPersistenceV1(", source
        )
        self.assertNotIn(
            "class BNBRealizedVolatilityPersistenceV1(", source
        )
        source_bytes = frontend.canonical_source(source)
        artifact_sha = hashlib.sha256(source_bytes).hexdigest()
        contract = frontend.contract_for(recipe, artifact_sha)
        self.assertEqual(contract["hot_asset"], "BTC/USDT:USDT")
        self.assertEqual(
            contract["data_requirements"]["execution_pairs"],
            ["BTC/USDT:USDT"],
        )
        with tempfile.TemporaryDirectory(prefix="qf-contract-") as raw:
            root = Path(raw)
            artifact = root / contract["artifact_file"]
            artifact.write_bytes(source_bytes)
            contract_path = root / f"{contract['candidate_id']}.contract.json"
            contract_path.write_text(
                json.dumps(contract, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            validated = candidate_engine.validate_contract(contract_path)
        self.assertTrue(validated["loadable_contract"], validated["validation_errors"])

    def test_bnb_trial_identity_is_backward_compatible(self):
        row = {
            "pair": "BNB/USDT:USDT",
            "candidate_id": "bnb_test",
            "strategy": "Test",
            "candidate_stage": "discovery",
            "timerange": "20250101-20250201",
            "strategy_artifact_sha256": "b" * 64,
            "parameter_set_id": "base",
            "fee": 0.0005,
            "slippage_assumption": 0.0005,
        }
        old_experiment = {
            "candidate_id": row["candidate_id"],
            "strategy": row["strategy"],
            "candidate_stage": row["candidate_stage"],
            "timerange": row["timerange"],
            "strategy_artifact_sha256": row["strategy_artifact_sha256"],
            "parameter_set_id": row["parameter_set_id"],
            "fee": row["fee"],
            "slippage_assumption": row["slippage_assumption"],
        }
        self.assertEqual(
            proposer.trial_record(row, 0)["experiment_signature"],
            stable_hash(old_experiment),
        )

    def test_asset_credit_is_not_blocked_by_another_asset(self):
        original = proposer.proposal_records_today
        proposer.proposal_records_today = lambda _reference=None: [
            {
                "candidate_id": "bnb-unresolved",
                "execution_asset": "BNB/USDT:USDT",
            }
        ]
        try:
            capacity = proposer.adaptive_evidence_capacity(
                {
                    "asset": "BTC/USDT:USDT",
                    "terminal_candidates": [],
                },
                [{"eligible": True}],
            )
        finally:
            proposer.proposal_records_today = original
        self.assertEqual(capacity["proposal_count"], 0)
        self.assertEqual(capacity["global_proposal_count"], 1)
        self.assertEqual(capacity["available_credits"], 1)

    def test_cross_asset_replication_is_not_blocked_by_bnb_novelty(self):
        shared_novelty = "realized_volatility_ratio_event_entry"
        catalog = {
            "recipes": [
                {
                    "candidate_id": "btc_realized_volatility_persistence_v1",
                    "execution_asset": "BTC/USDT:USDT",
                    "declared_novelty": shared_novelty,
                    "semantic_lineage_sha256": "b" * 64,
                    "renderer": "mechanism_spec_v2",
                    "information_gain_score": 90,
                }
            ]
        }
        bnb_state = {
            "candidates": [
                {
                    "candidate_id": "bnb_realized_volatility_persistence_v1",
                    "hot_asset": "BNB/USDT:USDT",
                    "declared_novelty": shared_novelty,
                    "semantic_lineage_sha256": "a" * 64,
                }
            ]
        }
        self.assertEqual(
            frontend.choose_recipe(bnb_state, catalog)["candidate_id"],
            "btc_realized_volatility_persistence_v1",
        )
        btc_state = {
            "candidates": [
                {
                    "candidate_id": "btc_prior_instance",
                    "hot_asset": "BTC/USDT:USDT",
                    "declared_novelty": shared_novelty,
                    "semantic_lineage_sha256": "c" * 64,
                }
            ]
        }
        self.assertIsNone(frontend.choose_recipe(btc_state, catalog))

    def test_safe_ingestion_accepts_hash_pinned_btc_artifact_task(self):
        source = "class BTCStrategy:\n    pass\n"
        artifact_sha = hashlib.sha256(source.encode()).hexdigest()
        rec = {
            "task_id": "btc-artifact-test",
            "task_type": "freqtrade_min_backtest",
            "target_node": "local-02",
            "source_metric": "asset_strategy_family_artifact",
            "require_worker_version": "V1.1.23.33",
            "required_capabilities": [
                "min_backtest_custom_strategy_payload_v1123_3"
            ],
            "params": {
                "task_family": "asset_strategy_family_artifact_v1",
                "pair": "BTC/USDT:USDT",
                "pairs": ["BTC/USDT:USDT"],
                "hot_asset": "BTC/USDT:USDT",
                "data_pairs": ["BTC/USDT:USDT"],
                "informative_pairs": [],
                "trading_mode": "futures",
                "market_type": "futures",
                "timeframe": "1h",
                "timerange": "20250601-20260713",
                "backtest_cache_policy": "none",
                "research_only": True,
                "live_forbidden": True,
                "deploy_forbidden": True,
                "dry_run_forbidden": True,
                "artifact_deploy_scope": "ephemeral_research_only",
                "candidate_stage": "discovery",
                "candidate_id": "btc_realized_volatility_persistence_v1",
                "strategy_class": "BTCRealizedVolatilityPersistenceV1",
                "strategy_file_content": source,
                "strategy_file_sha256": artifact_sha,
                "pre_emit_gate": {"status": "PASS"},
                "generated_by": "strategy_family_proposer_v2",
                "hypothesis_id": "hyp-btc-test",
                "single_innovation": "realized_volatility_persistence",
                "economic_mechanism": "test mechanism",
                "expected_regime": "volatility expansion",
                "baseline_lineage_sha256": "1" * 64,
                "feature_tags": ["realized_volatility", "return_persistence"],
                "source_gaps": ["NO_BTC_EQ"],
                "source_cluster_ids": ["asset-gap-btc"],
                "parent_failure_memory_fingerprint": "2" * 64,
                "knowledge_cutoff": "20260712",
                "oos_seal": {
                    "state": "SEALED_UNOBSERVED",
                    "one_shot": True,
                },
                "trial_budget": {"discovery_runs": 1},
                "sealed_oos_id": "sealed-oos-btc",
                "cost_model": {"fee_rate": 0.0005},
                "strategy_contract_sha256": "3" * 64,
                "orthogonality_score": 1.0,
                "mechanism_spec_sha256": "4" * 64,
            },
        }
        safe_ingestion.validate_strategy_family_artifact_task(rec)
        rec["params"]["pair"] = "DOGE/USDT:USDT"
        rec["params"]["pairs"] = ["DOGE/USDT:USDT"]
        rec["params"]["hot_asset"] = "DOGE/USDT:USDT"
        with self.assertRaisesRegex(
            ValueError, "execution_asset_outside_v7_universe"
        ):
            safe_ingestion.validate_strategy_family_artifact_task(rec)

    def test_safe_ingestion_accepts_btc_futures_continuity_task(self):
        expected_capabilities = [
            "futures_exact_window_continuity_v1123_35",
            "futures_mark_price_history_v1123_35",
            "futures_funding_history_v1123_35",
            "futures_mark_price_api_gap_repair_v1123_36",
        ]
        rec = {
            "task_id": "btc-continuity-test",
            "task_type": "freqtrade_futures_data_continuity",
            "target_node": "local-02",
            "require_worker_version": "V1.1.23.36",
            "required_capabilities": expected_capabilities,
            "params": {
                "task_family": "futures_data_continuity_repair_v1",
                "pair": "BTC/USDT:USDT",
                "pairs": ["BTC/USDT:USDT"],
                "hot_asset": "BTC/USDT:USDT",
                "market_type": "futures",
                "trading_mode": "futures",
                "timeframe": "1h",
                "timerange": "20250601-20260713",
                "startup_candle_count": 240,
                "required_components": ["ohlcv", "mark", "funding"],
                "proof_semantics": "futures_exact_window_continuity_v1",
                "candidate_id": "btc_realized_volatility_persistence_v1",
                "candidate_stage": "data_continuity_repair",
                "strategy_artifact_sha256": "5" * 64,
                "strategy_contract_sha256": "6" * 64,
                "repair_generation": 1,
                "research_only": True,
                "live_forbidden": True,
                "deploy_forbidden": True,
                "dry_run_forbidden": True,
            },
        }
        safe_ingestion.validate_futures_data_continuity_task(rec)
        rec["params"]["pair"] = "DOGE/USDT:USDT"
        rec["params"]["pairs"] = ["DOGE/USDT:USDT"]
        rec["params"]["hot_asset"] = "DOGE/USDT:USDT"
        with self.assertRaisesRegex(
            ValueError, "execution_asset_outside_v7_universe"
        ):
            safe_ingestion.validate_futures_data_continuity_task(rec)

    def test_absorber_accepts_asset_strategy_evidence(self):
        with tempfile.TemporaryDirectory(prefix="qf-evidence-") as raw:
            absorber.INBOX = Path(raw)
            stored = "btc.json"
            (absorber.INBOX / stored).write_text(
                json.dumps(
                    {
                        "pair": "BTC/USDT:USDT",
                        "timeframe": "1h",
                        "structured_backtest_result": {
                            "pair": "BTC/USDT:USDT",
                            "timeframe": "1h",
                            "total_trades": 20,
                        },
                    }
                ),
                encoding="utf-8",
            )
            loaded = absorber.load_evidence(
                {"stored_as": stored},
                {
                    "params": {
                        "task_family": "asset_strategy_family_artifact_v1",
                        "candidate_id": "btc_test",
                    }
                },
            )
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded[2]["pair"], "BTC/USDT:USDT")

    def test_spot_reference_cannot_satisfy_futures_factory_gates(self):
        original = factory_state.iter_jsonl
        original_ledgers = factory_state.LEDGERS
        factory_state.iter_jsonl = lambda *_args, **_kwargs: [
            {
                "strategy": "SpotAudit",
                "pair": "BNB/USDT",
                "timeframe": "1h",
                "source_task_id": "spot-1",
                "total_trades": 10,
                "profit_factor": 9.0,
                "net_pnl": 100.0,
                "candidate_gate_passed": True,
                "near_positive": True,
            },
            {
                "strategy": "FuturesEvidence",
                "pair": "BNB/USDT:USDT",
                "timeframe": "1h",
                "source_task_id": "futures-1",
                "total_trades": 10,
                "profit_factor": 0.8,
                "net_pnl": -2.0,
                "candidate_gate_passed": False,
                "near_positive": False,
            },
        ]
        factory_state.LEDGERS = (
            Path(TEMP_ROOT.name) / "factory-test-ledgers"
        )
        try:
            graph = factory_state.build_evidence_graph(
                {}, {"bnb_complete_status": {}}
            )
        finally:
            factory_state.iter_jsonl = original
            factory_state.LEDGERS = original_ledgers
        self.assertEqual(graph["eq_bnb_count"], 1)
        self.assertEqual(graph["eq_bnb_rows"][0]["pair"], "BNB/USDT:USDT")
        self.assertEqual(graph["eq_bnb_spot_reference_count"], 1)
        self.assertEqual(
            graph["eq_bnb_scope"], "BNB_USDT_USDT_FUTURES_ONLY"
        )

    def test_parked_oos_is_historical_focus_not_active_candidate(self):
        originals = {
            "load_contracts": candidate_engine.load_contracts,
            "latest_task_rows": candidate_engine.latest_task_rows,
            "latest_evidence_rows": candidate_engine.latest_evidence_rows,
            "continuity_rows": candidate_engine.continuity_rows,
            "stage_state": candidate_engine.stage_state,
        }
        candidate_engine.load_contracts = lambda: [
            {
                "candidate_id": "bnb_parked",
                "hot_asset": "BNB/USDT:USDT",
                "loadable_contract": True,
                "artifact_lifecycle": {"validated_at": "2026-07-01T00:00:00Z"},
            }
        ]
        candidate_engine.latest_task_rows = lambda: []
        candidate_engine.latest_evidence_rows = lambda: []
        candidate_engine.continuity_rows = lambda: []
        candidate_engine.stage_state = (
            lambda *_args, **_kwargs: {
                "stage": "OOS_SEALED_WAIT_FOR_WINDOW",
                "candidate_stage": "oos_validation",
                "dispatch_ready": False,
                "sealed_oos_window": "20260713-20260814",
            }
        )
        try:
            state = candidate_engine.build_state()
        finally:
            for name, value in originals.items():
                setattr(candidate_engine, name, value)
        self.assertEqual(state["active_candidate"], {})
        self.assertEqual(state["dispatchable_candidate"], {})
        self.assertEqual(
            state["historical_focus"]["candidate_id"], "bnb_parked"
        )
        self.assertEqual(state["parked_candidate_count"], 1)


if __name__ == "__main__":
    unittest.main()
