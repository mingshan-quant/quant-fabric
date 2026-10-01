#!/usr/bin/env python3

import json
import os
import tempfile
import unittest
from pathlib import Path


_TEST_ROOT = tempfile.TemporaryDirectory(prefix="qf-cross-organ-test-")
os.environ.setdefault("QF_ROOT", _TEST_ROOT.name)


def tearDownModule():
    _TEST_ROOT.cleanup()


class CanonicalProjectionTests(unittest.TestCase):
    def test_late_repair_of_old_execution_does_not_override_new_execution(self):
        from canonical_research_evidence import canonicalize_records

        old = {
            "candidate_id": "bnb_semivariance_shock_reversal_v1",
            "candidate_stage": "discovery",
            "source_task_id": "task-0700",
            "timestamp": "2026-07-15T07:00:46+00:00",
            "pair": "BNB/USDT:USDT",
            "timeframe": "1h",
            "timerange": "20250601-20260712",
            "strategy": "BNBSemivarianceShockReversalV1",
            "total_trades": 67,
            "bnb_min_backtest_absorption_key": "old-v1",
        }
        new = {
            **old,
            "source_task_id": "task-1411",
            "timestamp": "2026-07-15T14:12:14+00:00",
            "total_trades": 79,
            "bnb_min_backtest_absorption_key": "new-v1",
        }
        repaired_old = {
            **old,
            "bnb_min_backtest_absorption_key": "old-v2",
            "supersedes_bnb_min_backtest_absorption_key": "old-v1",
            "correction_reason": "semantic_repair",
            "absorbed_at": "2026-07-19T02:26:51+00:00",
        }
        projection = canonicalize_records([old, new, repaired_old])
        current = projection["latest_by_candidate_stage"][
            ("bnb_semivariance_shock_reversal_v1", "discovery")
        ]
        self.assertEqual(current["total_trades"], 79)
        self.assertEqual(len(projection["records"]), 2)
        control = projection["current_control_plane"]["records"]
        self.assertEqual(len(control), 1)
        self.assertEqual(control[0]["total_trades"], 79)


class ContinuityTests(unittest.TestCase):
    def test_undeclared_optional_components_never_waive_ohlcv_gap(self):
        from evidence_index_bnb_min_backtest_absorber import data_continuity_evaluation

        document = {
            "timeframe": "1h",
            "data_prepare": {
                "conversions": [
                    {"ok": True, "requested_window_ready": True}
                ]
            },
            "export_diagnostics": {
                "stderr_tail": (
                    "Missing data fillup for BNB/USDT:USDT, 1h: "
                    "before: 9073 - after: 9985 - 10.05%"
                )
            },
        }
        params = {
            "candidate_id": "candidate",
            "task_family": "bnb_strategy_family_artifact_v1",
            "strategy_file_sha256": "a" * 64,
            "timeframe": "1h",
            "timerange": "20250601-20260712",
        }
        result = data_continuity_evaluation(document, params)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["ohlcv_window_coverage"])
        self.assertTrue(result["checks"]["funding_history"])
        self.assertTrue(result["checks"]["mark_history"])

    def test_terminal_sample_failure_precedes_continuity_repair(self):
        from strategy_family_candidate_engine import stage_state

        contract = {
            "candidate_id": "thin_candidate",
            "hot_asset": "BNB/USDT:USDT",
            "loadable_contract": True,
            "artifact_sha256": "a" * 64,
            "windows": {"discovery": "20250601-20260712"},
            "gates": {
                "discovery": {
                    "minimum_trades": 20,
                    "minimum_profit_factor": 1.05,
                    "minimum_net_pnl": 0,
                    "minimum_slippage_stress_net": 0,
                    "maximum_drawdown": 0.15,
                    "maximum_unknown_exit_ratio": 0.05,
                }
            },
            "stake_amount": 100,
            "slippage_assumption": 0.0005,
        }
        row = {
            "candidate_id": "thin_candidate",
            "candidate_stage": "discovery",
            "timerange": "20250601-20260712",
            "total_trades": 5,
            "profit_total_abs": 1.8,
            "profit_factor": 4.7,
            "max_drawdown": 0.01,
            "exit_reason_unknown_ratio": 0,
            "data_continuity_gate": {"passed": False},
        }
        result = stage_state(
            contract,
            {},
            {("thin_candidate", "discovery"): {"_evidence_rows": [row]}},
            continuity_proofs=[],
        )
        self.assertEqual(result["stage"], "COLD_ARCHIVE_DISCOVERY_REJECT")
        self.assertFalse(result["dispatch_ready"])
        self.assertTrue(result["continuity_repair_suppressed"])
        self.assertEqual(result["terminal_failure_reasons"], ["sample_thickness"])

    def test_new_typed_contract_without_task_is_dispatch_ready(self):
        from strategy_family_candidate_engine import stage_state

        contract = {
            "candidate_id": "new_typed_candidate",
            "hot_asset": "BNB/USDT:USDT",
            "loadable_contract": True,
            "generated_by": "research_opportunity_compiler_v1",
            "artifact_sha256": "b" * 64,
            "contract_sha256_actual": "c" * 64,
            "windows": {"discovery": "20250601-20260712"},
        }
        result = stage_state(
            contract, {}, {}, continuity_proofs=[]
        )
        self.assertEqual(result["stage"], "DISCOVERY_READY")
        self.assertTrue(result["dispatch_ready"])


class OpportunityRendererTests(unittest.TestCase):
    def test_only_active_oos_wait_protects_future_inputs(self):
        from research_opportunity_compiler import sealed_knowledge_cutoff

        state = {
            "candidates": [
                {
                    "stage": "COLD_ARCHIVE_DISCOVERY_REJECT",
                    "oos_seal": {
                        "state": "SEALED_UNOBSERVED",
                        "knowledge_cutoff": "20260703",
                        "reuse_for_future_hypotheses_forbidden": True,
                    },
                },
                {
                    "stage": "OOS_SEALED_WAIT_FOR_WINDOW",
                    "oos_seal": {
                        "state": "SEALED_UNOBSERVED",
                        "knowledge_cutoff": "20260711",
                        "reuse_for_future_hypotheses_forbidden": True,
                    },
                },
            ]
        }
        self.assertEqual(sealed_knowledge_cutoff(state), "20260711")

    def test_typed_basis_card_renders_loadable_source(self):
        import strategy_research_frontend as frontend

        dimensions = {
            "alpha": "basis_dislocation",
            "response": "relative_value_reversion",
            "regime": "basis_extreme_with_liquid_price",
            "exit": "basis_normalization",
        }
        semantic = frontend.hypothesis_governor.semantic_lineage_sha256(
            dimensions, ["BNB/USDT:USDT"]
        )
        spec = {
            "mechanism_id": "basis_dislocation_relative_value_reversion_v1",
            "grammar_version": "typed_opportunity_compiler_v1",
            "dimensions": dimensions,
            "thresholds": {
                "basis_z": 1.5,
                "exit_z": 0.25,
                "minimum_abs_basis_rate": 0.0001,
            },
            "feature_tags": ["basis_rate", "compositional_mechanism_v4"],
            "data_pairs": ["BNB/USDT:USDT"],
            "informative_pairs": [
                {
                    "pair": "BNB/USDT:USDT",
                    "timeframe": "1h",
                    "candle_type": "mark",
                }
            ],
            "semantic_lineage_sha256": semantic,
        }
        card = {
            "eligible": True,
            "candidate_id": "bnb_basis_dislocation_relative_value_reversion_v1",
            "mechanism_id": spec["mechanism_id"],
            "strategy_class": "BNBBasisDislocationRelativeValueReversionV1",
            "mechanism_spec": spec,
        }
        state_path = frontend.LEDGERS / "research_opportunity_compiler_state.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"cards": [card]}), encoding="utf-8")
        recipe = {
            **card,
            "generated_by": "research_opportunity_compiler_v1",
            "template_id": spec["mechanism_id"],
            "mechanism_spec_sha256": frontend.stable_hash(spec),
            "semantic_lineage_sha256": semantic,
            "feature_tags": spec["feature_tags"],
            "orthogonality_score": 1.0,
        }
        source = frontend.render_mechanism_composition_v3(recipe)
        compile(source, "basis_strategy.py", "exec")
        self.assertIn('candle_type="mark"', source)
        self.assertIn('ALPHA_PROFILE = \'basis_dislocation\'', source)


class DeliveryRegistryTests(unittest.TestCase):
    def test_mutable_latest_snapshot_does_not_create_delivery_noise(self):
        from canonical_delivery_registry import project

        path = "/opt/quant-fabric/04_reports/resource_slim_manifest_latest.json"
        rows = [
            {
                "event_type": "DISCOVERED_AT_MIGRATION_BASELINE",
                "status": "BASELINE_EXISTING_UNREVIEWED",
                "delivery_id": "resource_slim_manifest_latest",
                "manifest_path": path,
                "delivery_identity": "old",
            },
            {
                "event_type": "DISCOVERED_NEW_DELIVERY",
                "status": "NEW_UNREVIEWED",
                "delivery_id": "resource_slim_manifest_latest",
                "manifest_path": path,
                "delivery_identity": "intermediate",
            },
            {
                "event_type": "MUTABLE_SNAPSHOT_REFRESH",
                "status": "MUTABLE_SNAPSHOT_NOT_A_DELIVERY",
                "delivery_id": "resource_slim_manifest_latest",
                "manifest_path": path,
                "delivery_identity": "current",
                "supersedes_delivery_identity": "intermediate",
            },
        ]
        state = project(rows, changed=1)
        self.assertEqual(state["delivery_count"], 1)
        self.assertEqual(state["new_unreviewed_count"], 0)
        self.assertEqual(state["mutable_snapshot_count"], 1)


if __name__ == "__main__":
    unittest.main()
