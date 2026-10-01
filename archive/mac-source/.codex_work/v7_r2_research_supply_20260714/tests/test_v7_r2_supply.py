#!/usr/bin/env python3
from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


WORK = Path(__file__).resolve().parents[1]
SCRIPTS = WORK / "staging" / "10_scripts"
SUPPORT = WORK.parents[0] / "D1D3_20260712" / "source"
REMOTE_SCRIPTS = WORK / "remote_current" / "10_scripts"
SNAPSHOT = WORK.parents[0] / "v7_root_review_20260713" / "remote_snapshot"


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_jsonl(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False) + "\n")


class V7R2SupplyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="qf-v7-r2-test-")
        self.root = Path(self.tmp.name)
        os.environ["QF_ROOT"] = str(self.root)
        for path in (str(SUPPORT), str(REMOTE_SCRIPTS), str(SCRIPTS)):
            if path not in sys.path:
                sys.path.insert(0, path)
        for name in (
            "strategy_family_candidate_engine",
            "strategy_family_proposer",
            "strategy_research_frontend",
            "v7_market_opportunity_engine",
            "safe_task_ingestion",
            "daily_report_v6",
            "evidence_index_bnb_min_backtest_absorber",
        ):
            sys.modules.pop(name, None)
        self.engine = importlib.import_module("strategy_family_candidate_engine")
        self.proposer = importlib.import_module("strategy_family_proposer")
        self.frontend = importlib.import_module("strategy_research_frontend")
        self.market = importlib.import_module("v7_market_opportunity_engine")
        self.ingestion = importlib.import_module("safe_task_ingestion")
        self.daily = importlib.import_module("daily_report_v6")
        self.bnb_absorber = importlib.import_module(
            "evidence_index_bnb_min_backtest_absorber"
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_market_state_joins_results_and_opens_research_inputs(self) -> None:
        write_json(
            self.root / "00_root_seed/current_root_package.json",
            {"current_root_package_version": "V7.0-R2-TEST"},
        )
        symbols = {}
        for pair, symbol in self.market.UNIVERSE.items():
            symbols[pair] = {
                "pair": pair,
                "symbol": symbol,
                "identity_ok": True,
                "current_market_metrics": {"mark_price": "1.0"},
            }
        write_json(
            self.root / "04_reports/binance_usdm_market_capability_v7.json",
            {"fetched_at": "2026-07-14T00:00:00+00:00", "symbols": symbols},
        )
        for pair in ("BTC/USDT:USDT", "ETH/USDT:USDT"):
            task_id = "coverage-" + pair[:3].lower()
            append_jsonl(
                self.root / "14_ledgers/tasks.jsonl",
                {
                    "task_id": task_id,
                    "status": "pending",
                    "source_metric": "v7_asset_data_coverage",
                    "params": {"pair": pair, "purpose": "v7_asset_data_coverage"},
                },
            )
            append_jsonl(
                self.root / "14_ledgers/results.jsonl",
                {"task_id": task_id, "status": "success", "timestamp": "2026-07-14T00:10:00+00:00"},
            )
        append_jsonl(
            self.root / "14_ledgers/execution_quality_ledger.jsonl",
            {"pair": "BNB/USDT:USDT", "net_pnl": -1, "timestamp": "2026-07-14T00:00:00+00:00"},
        )
        state = self.market.build_state(
            self.market.parse_ts("2026-07-14T01:00:00+00:00"), refresh_market=False
        )
        inputs = state["research_input_state"]
        self.assertTrue(inputs["bnb_ohlcv_1h"]["ready"])
        self.assertTrue(inputs["cross_asset_ohlcv_1h"]["ready"])
        self.assertTrue(inputs["futures_microstructure_current"]["ready"])
        self.assertTrue(
            state["research_opportunity_space"]["current_market_snapshot_is_not_backtest_evidence"]
        )

    def test_terminal_memory_produces_hash_pinned_cross_asset_recipe(self) -> None:
        candidate_state = json.loads(
            (SNAPSHOT / "strategy_family_candidate_state.json").read_text(encoding="utf-8")
        )
        scheduler = json.loads(
            (SNAPSHOT / "strategy_scheduler.json").read_text(encoding="utf-8")
        )
        radar = json.loads(
            (WORK / "preimage/14_ledgers/bnb_exploration_radar_state.json").read_text(encoding="utf-8")
        )
        catalog = json.loads(
            (WORK / "preimage/11_packages/strategy_family_candidates/strategy_family_recipe_catalog.json").read_text(encoding="utf-8")
        )
        memory = self.proposer.build_failure_memory(
            candidate_state,
            scheduler=scheduler,
            radar=radar,
            trial_state={"source_record_count": 531, "unique_experiment_count": 124},
        )
        memory["knowledge_cutoff"] = memory.get("knowledge_cutoff") or "20260706"
        market_state = {
            "research_input_state": {
                "bnb_ohlcv_1h": {"ready": True},
                "cross_asset_ohlcv_1h": {"ready": True},
            }
        }
        blueprint, scored = self.proposer.select_blueprint(
            memory, candidate_state, catalog, market_state=market_state
        )
        self.assertIsNotNone(blueprint)
        self.assertEqual(blueprint["mechanism_id"], "cross_asset_residual_momentum_v1")
        self.assertTrue(scored[0]["data_gate_passed"])
        recipe = self.proposer.recipe_from_blueprint(blueprint, memory)
        self.assertEqual(recipe["generated_by"], "strategy_family_proposer_v2")
        self.assertEqual(
            recipe["data_pairs"],
            ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"],
        )
        source = self.frontend.render_mechanism_spec_v2(recipe)
        compile(source, recipe["artifact_file"], "exec")
        artifact_sha = self.frontend.sha256_bytes(self.frontend.canonical_source(source))
        contract = self.frontend.contract_for(recipe, artifact_sha)
        candidate_dir = self.root / "11_packages/strategy_family_candidates"
        candidate_dir.mkdir(parents=True, exist_ok=True)
        artifact = candidate_dir / recipe["artifact_file"]
        artifact.write_bytes(self.frontend.canonical_source(source))
        contract_path = candidate_dir / f"{recipe['candidate_id']}.contract.json"
        write_json(contract_path, contract)
        validated = self.engine.validate_contract(contract_path)
        self.assertTrue(validated["loadable_contract"], validated["validation_errors"])
        self.assertEqual(contract["data_requirements"]["execution_pairs"], ["BNB/USDT:USDT"])
        self.assertEqual(contract["informative_timeframes"], ["1h"])
        self.assertEqual(contract["mechanism_spec_sha256"], recipe["mechanism_spec_sha256"])

    def test_short_completed_coverage_does_not_satisfy_active_contract_window(self) -> None:
        write_json(
            self.root / "00_root_seed/current_root_package.json",
            {"current_root_package_version": "V7.0-R2-TEST"},
        )
        symbols = {
            pair: {
                "pair": pair,
                "symbol": symbol,
                "identity_ok": True,
                "current_market_metrics": {"mark_price": "1.0"},
            }
            for pair, symbol in self.market.UNIVERSE.items()
        }
        write_json(
            self.root / "04_reports/binance_usdm_market_capability_v7.json",
            {"fetched_at": "2026-07-14T00:00:00+00:00", "symbols": symbols},
        )
        candidate_dir = self.root / "11_packages/strategy_family_candidates"
        contract_path = candidate_dir / "cross.contract.json"
        write_json(contract_path, {
            "data_requirements": {
                "data_pairs": [
                    "BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"
                ],
                "historical_ranges": {
                    "1h": {"start_date": "2025-05-15", "end_date": "20260707"}
                },
            }
        })
        write_json(
            self.root / "14_ledgers/strategy_research_frontend_state.json",
            {"materialization": None, "status": "ACTIVE_CANDIDATE"},
        )
        write_json(
            self.root / "14_ledgers/strategy_family_candidate_state.json",
            {
                "active_candidate": {
                    "candidate_id": "cross",
                    "contract_path": str(contract_path),
                    "loadable_contract": True,
                }
            },
        )
        for pair in ("BTC/USDT:USDT", "ETH/USDT:USDT"):
            task_id = "short-" + pair[:3].lower()
            append_jsonl(self.root / "14_ledgers/tasks.jsonl", {
                "task_id": task_id,
                "status": "pending",
                "source_metric": "v7_asset_data_coverage",
                "params": {"pair": pair, "purpose": "v7_asset_data_coverage"},
            })
            append_jsonl(self.root / "14_ledgers/results.jsonl", {
                "task_id": task_id,
                "status": "success",
                "timestamp": "2026-07-14T00:10:00+00:00",
                "details": {
                    "freqtrade_data_conversions": {
                        "1h": {
                            "ok": True,
                            "first_candle_ms": 1776124800000,
                            "last_candle_ms": 1783897200000,
                        }
                    }
                },
            })
        append_jsonl(
            self.root / "14_ledgers/execution_quality_ledger.jsonl",
            {"pair": "BNB/USDT:USDT", "net_pnl": -1, "timestamp": "2026-07-14T00:00:00+00:00"},
        )
        append_jsonl(
            self.root / "14_ledgers/heartbeats.jsonl",
            {
                "node_id": "local-02", "timestamp": "2026-07-14T00:59:00+00:00",
                "capabilities": [
                    "binance_vision_public_data", "incremental_split_download",
                    "freqtrade_native_windows",
                ],
                "current_task": "",
            },
        )
        state = self.market.build_state(
            self.market.parse_ts("2026-07-14T01:00:00+00:00"), refresh_market=False
        )
        self.assertFalse(state["research_input_state"]["cross_asset_ohlcv_1h"]["ready"])
        candidates = state["opportunity_candidates"]
        self.assertEqual({row["target_pair"] for row in candidates}, {
            "BTC/USDT:USDT", "ETH/USDT:USDT",
        })
        self.assertTrue(all(row["timeframes"] == ["1h"] for row in candidates))
        self.assertTrue(all(row["timerange"] == "20250515-20260707" for row in candidates))

    def test_single_pair_v2_recipe_does_not_prepare_unused_four_hour_data(self) -> None:
        mechanism = next(
            row for row in self.proposer.MECHANISM_GRAMMAR
            if row["mechanism_id"] == "realized_volatility_persistence_v1"
        )
        blueprint = self.proposer.mechanism_blueprints({
            "research_input_state": {"bnb_ohlcv_1h": {"ready": True}}
        })[1]
        blueprint["orthogonality_score"] = 1.0
        blueprint["covered_gaps"] = [
            "MECHANISM_NOT_PROBED:realized_volatility_persistence_v1"
        ]
        memory = {
            "memory_fingerprint": "a" * 64,
            "knowledge_cutoff": "20260706",
            "failure_clusters": [],
        }
        recipe = self.proposer.recipe_from_blueprint(blueprint, memory)
        self.assertEqual(recipe["mechanism_spec"]["mechanism_id"], mechanism["mechanism_id"])
        contract = self.frontend.contract_for(recipe, "b" * 64)
        self.assertEqual(contract["informative_timeframes"], [])
        self.assertNotIn("4h", contract["data_requirements"]["historical_ranges"])

    def test_data_dependency_failures_do_not_consume_economic_retry_budget(self) -> None:
        artifact_sha = "a" * 64
        contract_sha = "b" * 64
        contract = {
            "candidate_id": "bnb_cross_asset_residual_momentum_v1",
            "generated_by": "strategy_family_proposer_v2",
            "loadable_contract": True,
            "artifact_sha256": artifact_sha,
            "artifact_sha256_actual": artifact_sha,
            "contract_sha256_actual": contract_sha,
            "windows": {"discovery": "20250601-20260707"},
            "data_requirements": {
                "data_pairs": [
                    "BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"
                ]
            },
        }
        market_input = {
            "ready": True,
            "assets": {
                pair: {
                    "ready": True,
                    "range_checks": {
                        "1h": {
                            "actual_first_candle_ms": 1747267200000,
                            "actual_last_candle_ms": 1783897200000,
                            "required_first_candle_ms": 1747267200000,
                            "required_last_candle_ms": 1783465200000,
                            "ready": True,
                        }
                    },
                }
                for pair in ("BTC/USDT:USDT", "ETH/USDT:USDT")
            },
        }
        write_json(
            self.root / "14_ledgers/multi_asset_factory_state_v7.json",
            {"research_input_state": {"cross_asset_ohlcv_1h": market_input}},
        )
        task = {
            "status": "failed",
            "failure_reason": "no_data_found",
            "_attempt_count": 2,
            "_dependency_attempt_fingerprints": [],
            "params": {
                "candidate_id": contract["candidate_id"],
                "candidate_stage": "discovery",
                "strategy_file_sha256": artifact_sha,
                "strategy_contract_sha256": contract_sha,
                "timerange": "20250601-20260707",
            },
        }
        state = self.engine.stage_state(
            contract, {(contract["candidate_id"], "discovery"): task}, {}
        )
        self.assertEqual(state["stage"], "DISCOVERY_RETRY_READY")
        self.assertTrue(state["dispatch_ready"])
        fingerprint = state["dependency_readiness_fingerprint"]

        task["_dependency_attempt_fingerprints"] = [fingerprint]
        blocked = self.engine.stage_state(
            contract, {(contract["candidate_id"], "discovery"): task}, {}
        )
        self.assertEqual(
            blocked["stage"], "DISCOVERY_DEPENDENCY_PROOF_FAILED_ENGINEERING_REPAIR"
        )
        self.assertFalse(blocked["dispatch_ready"])

    def test_candidate_gate_keeps_thin_edge_below_discovery_threshold(self) -> None:
        params = {
            "task_family": "bnb_strategy_family_artifact_v1",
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
            "total_trades": 70,
            "profit_total_abs": 1.46,
            "profit_factor": 1.02,
            "max_drawdown": 0.0018,
            "exit_reason_unknown_ratio": 0,
        }
        self.assertEqual(self.bnb_absorber.minimum_trades_gate(params), 20)
        gate = self.bnb_absorber.candidate_gate_evaluation(
            structured, params, slippage_stress_net=-5.54
        )
        self.assertIsNotNone(gate)
        self.assertFalse(gate["passed"])
        self.assertEqual(
            gate["failed_checks"], ["profit_factor", "slippage_stress_net"]
        )

    def test_v2_inline_task_ingestion_requires_data_bridge_without_widening_execution(self) -> None:
        source = self.frontend.render_cross_asset_residual_momentum_v1()
        source_sha = self.frontend.sha256_bytes(self.frontend.canonical_source(source))
        params = {
            "task_family": "bnb_strategy_family_artifact_v1",
            "pair": "BNB/USDT:USDT",
            "pairs": ["BNB/USDT:USDT"],
            "data_pairs": ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"],
            "informative_pairs": [
                {"pair": "BTC/USDT:USDT", "timeframe": "1h"},
                {"pair": "ETH/USDT:USDT", "timeframe": "1h"},
            ],
            "trading_mode": "futures",
            "market_type": "futures",
            "timeframe": "1h",
            "timerange": "20250601-20251201",
            "backtest_cache_policy": "none",
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
            "artifact_deploy_scope": "ephemeral_research_only",
            "candidate_stage": "discovery",
            "candidate_id": "bnb_cross_asset_residual_momentum_v1",
            "strategy_class": "BNBCrossAssetResidualMomentumV1",
            "strategy_file_content": source,
            "strategy_file_sha256": source_sha,
            "pre_emit_gate": {"status": "PASS"},
            "generated_by": "strategy_family_proposer_v2",
            "hypothesis_id": "h1",
            "single_innovation": "cross_asset_residual_momentum",
            "economic_mechanism": "residual momentum",
            "expected_regime": "directional market",
            "baseline_lineage_sha256": "a" * 64,
            "feature_tags": ["cross_asset_beta", "residual_momentum"],
            "source_gaps": ["MECHANISM_NOT_PROBED:cross_asset_residual_momentum_v1"],
            "source_cluster_ids": ["terminal_failure_memory"],
            "parent_failure_memory_fingerprint": "b" * 64,
            "knowledge_cutoff": "20260706",
            "oos_seal": {"state": "SEALED_UNOBSERVED", "one_shot": True},
            "trial_budget": {"maximum_discovery_runs": 1},
            "sealed_oos_id": "seal-1",
            "cost_model": {"fee": 0.0005},
            "strategy_contract_sha256": "c" * 64,
            "mechanism_spec_sha256": "d" * 64,
            "orthogonality_score": 0.8,
        }
        task = {
            "task_id": "v7-r2-test",
            "task_type": "freqtrade_min_backtest",
            "source_metric": "bnb_strategy_family_artifact",
            "target_node": "local-02",
            "require_worker_version": "V1.1.23.34",
            "required_capabilities": ["informative_pair_data_bridge_v1123_34"],
            "params": params,
        }
        self.ingestion.validate_strategy_family_artifact_task(task)
        task["params"]["pairs"] = ["BNB/USDT:USDT", "BTC/USDT:USDT"]
        with self.assertRaisesRegex(ValueError, "execution_pairs_must_equal_bnb_hot_asset"):
            self.ingestion.validate_strategy_family_artifact_task(task)

    def test_daily_dashboard_counts_only_canonical_research_flow(self) -> None:
        timestamp = "2026-07-14T01:00:00+00:00"
        append_jsonl(
            self.root / "14_ledgers/tasks.jsonl",
            {
                "task_id": "research-1", "timestamp": timestamp,
                "params": {"pair": "BNB/USDT:USDT", "research_only": True},
            },
        )
        append_jsonl(
            self.root / "14_ledgers/tasks.jsonl",
            {
                "task_id": "noise-1", "timestamp": timestamp,
                "params": {"pair": "BTC/USDT:USDT", "research_only": False},
            },
        )
        append_jsonl(
            self.root / "14_ledgers/results.jsonl",
            {"task_id": "research-1", "status": "success", "timestamp": timestamp},
        )
        append_jsonl(
            self.root / "14_ledgers/evidence_index.jsonl",
            {"task_id": "research-1", "timestamp": timestamp},
        )
        append_jsonl(
            self.root / "14_ledgers/strategy_family_proposals.jsonl",
            {"candidate_id": "c1", "timestamp": timestamp},
        )
        candidate_state = {"candidates": [{"stage": "COLD_ARCHIVE_DISCOVERY_REJECT"}]}
        governor = {
            "status": "PROPOSAL_READY",
            "blueprint_evaluations": [{"eligible": True}],
        }
        metrics = self.daily.research_flow_metrics(
            self.daily.parse_ts("2026-07-14T02:00:00+00:00"),
            candidate_state,
            {"candidate_count": 2},
            governor,
        )
        today = metrics["periods"]["today"]
        self.assertEqual(today["tasks"], 1)
        self.assertEqual(today["completed"], 1)
        self.assertEqual(today["evidence"], 1)
        self.assertEqual(today["blueprints"], 1)
        self.assertEqual(metrics["radar_opportunities"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
