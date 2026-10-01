#!/usr/bin/env python3

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)
    return module


class CandidateEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "14_ledgers").mkdir(parents=True)
        (self.root / "04_reports").mkdir(parents=True)
        candidate_dir = self.root / "11_packages" / "strategy_family_candidates"
        candidate_dir.mkdir(parents=True)
        shutil.copy2(HERE / "BNBVolatilitySqueezeBreakoutV1.py", candidate_dir)
        shutil.copy2(HERE / "bnb_volatility_squeeze_breakout_v1.contract.json", candidate_dir)
        for name in ("tasks.jsonl", "results.jsonl", "structured_backtest_results.jsonl"):
            (self.root / "14_ledgers" / name).write_text("", encoding="utf-8")
        (self.root / "14_ledgers" / "bnb_factory_state.json").write_text(
            json.dumps({
                "verified_positive": 0,
                "forward_candidate": 0,
                "live_small_readiness": "NOT_READY",
            }),
            encoding="utf-8",
        )
        os.environ["QF_ROOT"] = str(self.root)
        sys.path.insert(0, str(HERE))
        self.engine = load_module("candidate_engine_test", "strategy_family_candidate_engine.py")

    def tearDown(self):
        self.tmp.cleanup()

    def append_structured(self, stage, net, pf, trades=30):
        row = {
            "event": "structured_backtest_result_absorbed",
            "timestamp": "2026-07-11T00:00:00+00:00",
            "candidate_id": "bnb_volatility_squeeze_breakout_v1",
            "candidate_stage": stage,
            "total_trades": trades,
            "net_pnl": net,
            "profit_factor": pf,
            "max_drawdown": 0.08,
            "exit_reason_unknown_ratio": 0.0,
            "source_task_id": f"test-{stage}",
        }
        with (self.root / "14_ledgers" / "structured_backtest_results.jsonl").open("a") as handle:
            handle.write(json.dumps(row) + "\n")

    def test_bounded_progression_and_hard_gates(self):
        initial = self.engine.build_state()
        self.assertEqual(initial["status"], "CANDIDATE_READY")
        self.assertEqual(initial["active_candidate"]["candidate_stage"], "discovery")
        self.assertEqual(initial["hard_gates"]["verified_positive"], 0)

        self.append_structured("discovery", net=8.0, pf=1.2, trades=30)
        oos_ready = self.engine.build_state()
        self.assertEqual(oos_ready["active_candidate"]["candidate_stage"], "oos_validation")
        self.assertEqual(oos_ready["active_candidate"]["stage"], "OOS_READY")

        self.append_structured("oos_validation", net=-2.0, pf=0.7, trades=10)
        rejected = self.engine.build_state()
        self.assertEqual(rejected["status"], "NO_DISPATCHABLE_CANDIDATE")
        self.assertEqual(rejected["candidates"][0]["stage"], "COLD_ARCHIVE_OOS_REJECT")
        self.assertEqual(rejected["hard_gates"]["forward_candidate"], 0)
        self.assertEqual(rejected["hard_gates"]["live_small_readiness"], "NOT_READY")

    def test_no_data_routes_one_backfill_then_one_retry(self):
        candidate_id = "bnb_volatility_squeeze_breakout_v1"
        task = {
            "task_id": "discovery-1",
            "task_type": "freqtrade_min_backtest",
            "status": "pending",
            "timestamp": "2026-07-11T00:00:00+00:00",
            "params": {"candidate_id": candidate_id, "candidate_stage": "discovery"},
        }
        (self.root / "14_ledgers" / "tasks.jsonl").write_text(
            json.dumps(task) + "\n", encoding="utf-8"
        )
        failed = {
            "task_id": "discovery-1",
            "status": "failed",
            "timestamp": "2026-07-11T00:01:00+00:00",
            "details": {"result_status": "failed", "failure_reason": "no_data_found"},
        }
        (self.root / "14_ledgers" / "results.jsonl").write_text(
            json.dumps(failed) + "\n", encoding="utf-8"
        )
        backfill_ready = self.engine.build_state()
        self.assertEqual(
            backfill_ready["active_candidate"]["stage"],
            "DISCOVERY_DATA_BACKFILL_READY",
        )
        self.assertEqual(
            backfill_ready["active_candidate"]["candidate_stage"], "data_backfill"
        )

        backfill_task = {
            "task_id": "backfill-1",
            "task_type": "freqtrade_download_sample_data",
            "status": "pending",
            "timestamp": "2026-07-11T00:02:00+00:00",
            "params": {"candidate_id": candidate_id, "candidate_stage": "data_backfill"},
        }
        with (self.root / "14_ledgers" / "tasks.jsonl").open("a") as handle:
            handle.write(json.dumps(backfill_task) + "\n")
        backfill_result = {
            "task_id": "backfill-1",
            "status": "success",
            "timestamp": "2026-07-11T00:03:00+00:00",
            "details": {"result_status": "success", "status_ok": True},
        }
        with (self.root / "14_ledgers" / "results.jsonl").open("a") as handle:
            handle.write(json.dumps(backfill_result) + "\n")
        retry_ready = self.engine.build_state()
        self.assertEqual(retry_ready["active_candidate"]["stage"], "DISCOVERY_RETRY_READY")
        self.assertEqual(retry_ready["active_candidate"]["candidate_stage"], "discovery")


class IngestionAndAbsorberTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HERE))
        cls.ingestion = load_module("safe_ingestion_test", "safe_task_ingestion.py")
        cls.absorber = load_module("min_absorber_test", "evidence_index_bnb_min_backtest_absorber.py")
        cls.observer = load_module("observer_bridge_test", "observer_candidate_bridge.py")

    def candidate_task(self):
        content = (HERE / "BNBVolatilitySqueezeBreakoutV1.py").read_text(encoding="utf-8")
        contract = json.loads(
            (HERE / "bnb_volatility_squeeze_breakout_v1.contract.json").read_text(encoding="utf-8")
        )
        return {
            "task_id": "test-artifact-discovery",
            "task_type": "freqtrade_min_backtest",
            "target_node": "local-02",
            "source_metric": "bnb_strategy_family_artifact",
            "params": {
                "task_family": "bnb_strategy_family_artifact_v1",
                "pair": "BNB/USDT:USDT",
                "timeframe": "1h",
                "timerange": "20250601-20251201",
                "market_type": "futures",
                "trading_mode": "futures",
                "candidate_id": contract["candidate_id"],
                "candidate_stage": "discovery",
                "strategy_class": contract["strategy_class"],
                "strategy_file_content": content,
                "strategy_file_sha256": contract["artifact_sha256"],
                "artifact_deploy_scope": "ephemeral_research_only",
                "backtest_cache_policy": "none",
                "research_only": True,
                "live_forbidden": True,
                "deploy_forbidden": True,
                "dry_run_forbidden": True,
                "pre_emit_gate": {"status": "PASS"},
            },
        }

    def test_ingestion_schema_rejects_hash_drift(self):
        task = self.candidate_task()
        rec = self.ingestion.normalize_task(task, "unit", False)
        self.assertEqual(rec["target_node"], "local-02")
        task["params"]["strategy_file_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "strategy_file_sha256_mismatch"):
            self.ingestion.normalize_task(task, "unit", False)

    def test_absorber_preserves_candidate_identity_without_opening_gates(self):
        task = self.candidate_task()
        structured = {
            "strategy": "BNBVolatilitySqueezeBreakoutV1",
            "pair": "BNB/USDT:USDT",
            "timeframe": "1h",
            "timerange": "20250601-20251201",
            "total_trades": 30,
            "profit_total_abs": 8.0,
            "profit_factor": 1.2,
            "max_drawdown": 0.08,
            "exit_reason_unknown_ratio": 0.0,
        }
        row, eq = self.absorber.build_records(
            {"task_id": task["task_id"], "stored_as": "fixture.json"},
            {"promotion_decision": {"promote_candidate": True}},
            structured,
            "fixture-key",
            task,
        )
        self.assertEqual(row["candidate_stage"], "discovery")
        self.assertEqual(eq["promotion_decision"], "research_only_candidate_stage_evaluation")
        self.assertEqual(eq["verified_positive"], 0)
        self.assertEqual(eq["forward_candidate"], 0)
        self.assertEqual(eq["live_small_readiness"], "NOT_READY")

    def test_absorber_cold_missing_evidence_does_not_poison_hot_run(self):
        old = {"task_id": "old-bnb-min-backtest", "timestamp": "2026-05-01T00:00:00+00:00"}
        reason = self.absorber.missing_evidence_skip_reason(
            old,
            {},
            now=datetime(2026, 7, 11, tzinfo=timezone.utc),
        )
        self.assertEqual(reason, "outside_hot_retention_window")
        non_hot = {"task_id": "old-btc-min-backtest", "timestamp": "2026-07-11T00:00:00+00:00"}
        self.assertEqual(
            self.absorber.missing_evidence_skip_reason(
                non_hot,
                {"params": {"pair": "BTC/USDT:USDT"}},
                now=datetime(2026, 7, 11, tzinfo=timezone.utc),
            ),
            "non_hot_asset",
        )

    def test_observer_builds_one_pre_emit_pass_artifact_task(self):
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            ledgers = root / "14_ledgers"
            candidate_dir = root / "11_packages" / "strategy_family_candidates"
            worker_dir = root / "11_packages" / "local-worker-client_windows_v1"
            ledgers.mkdir(parents=True)
            candidate_dir.mkdir(parents=True)
            worker_dir.mkdir(parents=True)
            shutil.copy2(HERE / "BNBVolatilitySqueezeBreakoutV1.py", candidate_dir)
            shutil.copy2(HERE / "bnb_volatility_squeeze_breakout_v1.contract.json", candidate_dir)
            worker_source = worker_dir / "local_worker_client.py"
            worker_source.write_text(
                "class QuantFabricSampleStrategy:\n    pass\nclass QFMatrix_Test:\n    pass\n",
                encoding="utf-8",
            )
            (ledgers / "structured_backtest_results.jsonl").write_text("", encoding="utf-8")
            gate = sys.modules["hypothesis_execution_gate"]
            gate.ROOT = root
            gate.LEDGERS = ledgers
            gate.REPORTS = root / "04_reports"
            gate.WORKER_SOURCE = worker_source
            gate.STRATEGY_REGISTRY = ledgers / "strategy_artifact_registry.json"
            gate.LINEAGE_REGISTRY = ledgers / "baseline_lineage_registry.json"
            gate.CANDIDATE_DIR = candidate_dir
            gate.build_registries(write=True)

            contract = json.loads(
                (candidate_dir / "bnb_volatility_squeeze_breakout_v1.contract.json").read_text()
            )
            candidate = {
                "candidate_id": contract["candidate_id"],
                "candidate_stage": "discovery",
                "reason": contract["hypothesis"],
                "declared_novelty": contract["declared_novelty"],
                "parent_failure_cluster": contract["parent_failure_cluster"],
                "target_pair": contract["hot_asset"],
                "timeframe": contract["timeframe"],
                "informative_timeframes": contract["informative_timeframes"],
                "timerange": contract["windows"]["discovery"],
                "strategy_class": contract["strategy_class"],
                "artifact_path": str(candidate_dir / contract["artifact_file"]),
                "artifact_sha256": contract["artifact_sha256"],
                "contract_path": str(candidate_dir / "bnb_volatility_squeeze_breakout_v1.contract.json"),
                "contract_schema_version": contract["schema_version"],
                "gates": contract["gates"]["discovery"],
                "validation_plan": contract["validation_plan"],
                "fee": contract["fee"],
                "slippage_assumption": contract["slippage_assumption"],
                "stake_amount": contract["stake_amount"],
                "max_open_trades": contract["max_open_trades"],
                "state_fingerprint": "fixture-state",
            }
            task = self.observer.build_task(
                "bnb_strategy_family_artifact",
                self.observer.HANDLER_MAP["bnb_strategy_family_artifact"],
                "20260711",
                market_context={"density_score": 0},
                candidate=candidate,
            )
            result = self.observer.annotate_task(task)
            self.assertEqual(result["status"], "PASS", result)
            self.assertEqual(task["params"]["task_family"], "bnb_strategy_family_artifact_v1")
            self.assertEqual(task["params"]["backtest_cache_policy"], "none")
            self.assertTrue(task["params"]["research_only"])
            self.ingestion.validate_strategy_family_artifact_task(task)

            backfill_candidate = {
                **candidate,
                "candidate_stage": "data_backfill",
                "timerange": "20250415-20260301",
                "timeframes": ["1h", "4h"],
                "historical_ranges": contract["data_requirements"]["historical_ranges"],
                "range_fingerprint": "1" * 64,
                "dedup_key": "strategy_family_data_backfill_fixture_1234567890",
                "retry_generation": 1,
            }
            backfill = self.observer.build_task(
                "bnb_strategy_family_data_backfill",
                self.observer.HANDLER_MAP["bnb_strategy_family_data_backfill"],
                "20260711",
                market_context={"density_score": 0},
                candidate=backfill_candidate,
            )
            self.assertEqual(self.observer.annotate_task(backfill)["status"], "PASS")
            self.ingestion.validate_strategy_family_data_backfill_task(backfill)

    def test_terminal_parent_suppresses_cross_day_repeat_axes(self):
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            ledgers = root / "14_ledgers"
            ledgers.mkdir(parents=True)
            candidate_state = ledgers / "strategy_family_candidate_state.json"
            candidate_state.write_text(
                json.dumps({
                    "active_candidate": {"stage": "COLD_ARCHIVE_DISCOVERY_REJECT"},
                }),
                encoding="utf-8",
            )
            (ledgers / "strategy_scheduler.json").write_text(
                json.dumps({
                    "bnb_complete_status": {
                        "next_experiment": {"state": "PARENT_COLD_ARCHIVE_READY"},
                    },
                }),
                encoding="utf-8",
            )
            old_ledger = self.observer.LEDGER
            old_state = self.observer.STRATEGY_FAMILY_CANDIDATE_STATE
            try:
                self.observer.LEDGER = str(ledgers)
                self.observer.STRATEGY_FAMILY_CANDIDATE_STATE = str(candidate_state)
                self.assertTrue(self.observer.bnb_parent_and_candidate_terminal())
            finally:
                self.observer.LEDGER = old_ledger
                self.observer.STRATEGY_FAMILY_CANDIDATE_STATE = old_state


class WorkerWindowPreflightTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = load_module("worker_v112331_test", "local_worker_client.py")
        cls.client = cls.worker.LocalWorker.__new__(cls.worker.LocalWorker)

    def test_custom_strategy_class_text_scan(self):
        self.assertTrue(
            self.client._strategy_file_contains_class(
                HERE / "BNBVolatilitySqueezeBreakoutV1.py",
                "BNBVolatilitySqueezeBreakoutV1",
            )
        )

    def test_fixed_timerange_coverage_fails_closed(self):
        params = {
            "timerange": "20250601-20251201",
            "startup_candle_count_by_timeframe": {"1h": 240},
        }
        late = self.client._conversion_window_check(
            {
                "ok": True,
                "first_candle_ms": 1775692800000,
                "last_candle_ms": 1783638000000,
            },
            "1h",
            params,
        )
        self.assertFalse(late["requested_window_ready"])
        covered = self.client._conversion_window_check(
            {
                "ok": True,
                "first_candle_ms": 1747267200000,
                "last_candle_ms": 1764543600000,
            },
            "1h",
            params,
        )
        self.assertTrue(covered["requested_window_ready"])

    def test_research_only_candidate_never_self_promotes_thin_sample(self):
        decision = self.client._decision_from_structured_backtest(
            {
                "total_trades": 9,
                "profit_total_abs": 11.4293271,
                "profit_factor": 3.234501,
                "winrate": 77.78,
                "max_drawdown": 0.0003628298,
                "exit_reason_unknown_ratio": 0.0,
            },
            {
                "task_family": "bnb_strategy_family_artifact_v1",
                "research_only": True,
                "dry_run_forbidden": True,
                "stake_amount": 100.0,
                "slippage_assumption": 0.0005,
                "success_gates": {
                    "minimum_trades": 20,
                    "minimum_net_pnl": 0.0,
                    "minimum_profit_factor": 1.05,
                    "maximum_drawdown": 0.15,
                    "maximum_unknown_exit_ratio": 0.05,
                    "minimum_slippage_stress_net": 0.0,
                },
            },
        )
        self.assertFalse(decision["candidate_gate_passed"])
        self.assertTrue(decision["research_signal_positive"])
        self.assertFalse(decision["promote_candidate"])
        self.assertFalse(decision["dry_run_candidate"])
        self.assertTrue(decision["needs_more_sample"])


if __name__ == "__main__":
    unittest.main()
