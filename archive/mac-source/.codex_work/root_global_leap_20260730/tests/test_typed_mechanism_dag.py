from __future__ import annotations

import copy
import hashlib
import importlib
import json
import math
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


HERE = Path(__file__).resolve()
WORK = HERE.parents[1] / "work"
sys.path.insert(0, str(WORK))


def stable_hash(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()


canonical = types.ModuleType("canonical_research_evidence")
canonical.stable_hash = stable_hash
canonical.canonicalize_records = lambda rows, **_: rows
sys.modules.setdefault("canonical_research_evidence", canonical)


def read_jsonl_tail(path, *, limit, max_bytes, include_recovered=False):
    records = []
    errors = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        lines = []
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append({"line_number": line_number, "error": str(exc)})
            continue
        if isinstance(value, dict):
            records.append(value)
    return {"records": records, "errors": errors, "quarantined": []}


safe_reader = types.ModuleType("jsonl_safe_reader")
safe_reader.read_jsonl_tail = read_jsonl_tail
sys.modules.setdefault("jsonl_safe_reader", safe_reader)


projector = types.ModuleType("canonical_research_evidence_projector")
projector.refresh = lambda **_: {}
sys.modules.setdefault("canonical_research_evidence_projector", projector)
sys.modules.setdefault(
    "strategy_family_candidate_engine",
    types.ModuleType("strategy_family_candidate_engine"),
)


class TypedMechanismDagTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.ledgers = self.root / "14_ledgers"
        self.reports = self.root / "04_reports"
        self.ledgers.mkdir(parents=True)
        self.reports.mkdir(parents=True)
        os.environ["QF_ROOT"] = str(self.root)
        os.environ["QF_MECHANISM_REGISTRY"] = str(
            WORK / "research_mechanism_registry_v1.json"
        )
        import research_opportunity_compiler
        import strategy_family_proposer

        self.compiler = importlib.reload(research_opportunity_compiler)
        self.proposer = importlib.reload(strategy_family_proposer)
        self._write_fixture_state()

    def tearDown(self):
        self.temporary.cleanup()

    def write_json(self, path: Path, value) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def candidate(self, candidate_id: str, alpha: str, stage="COLD_ARCHIVE_REJECTED"):
        return {
            "candidate_id": candidate_id,
            "stage": stage,
            "execution_asset": "BNB/USDT:USDT",
            "mechanism_dimensions": {
                "alpha": alpha,
                "response": "historical",
                "regime": "historical",
                "exit": "historical",
            },
            "evaluations": {
                "discovery": {
                    "canonical_execution_id": f"execution-{alpha}",
                    "evidence_ref": f"evidence-{alpha}",
                    "checks": {
                        "data_continuity": True,
                        "net_after_fee": False,
                        "profit_factor": False,
                    },
                }
            },
        }

    def _write_fixture_state(self) -> None:
        dimensions = {
            "alpha": "positioning_flow_confirmation",
            "response": "positioning_confirmed_continuation",
            "regime": "flow_oi_alignment_with_liquid_price",
            "exit": "positioning_normalization",
        }
        positioning_id = (
            "bnb_positioning_flow_confirmation_positioning_confirmed_continuation_"
            f"{stable_hash(dimensions)[:10]}_v2"
        )
        self.positioning_id = positioning_id
        terminal = [
            self.candidate(
                "bnb_basis_dislocation_relative_value_reversion_v1",
                "basis_dislocation",
            ),
            self.candidate(
                "bnb_taker_flow_imbalance_flow_persistence_v1",
                "taker_flow_imbalance",
            ),
            self.candidate(
                "bnb_open_interest_impulse_deleveraging_continuation_v1",
                "open_interest_impulse",
            ),
            self.candidate(positioning_id, "positioning_flow_confirmation"),
        ]
        sealed = {
            "candidate_id": "bnb_semivariance_shock_reversal_v1",
            "stage": "OOS_SEALED_WAIT_FOR_WINDOW",
            "oos_seal": {
                "knowledge_cutoff": "20260711",
                "reuse_for_future_hypotheses_forbidden": True,
                "state": "SEALED_UNTIL_WINDOW",
            },
        }
        self.write_json(
            self.ledgers / "strategy_family_candidate_state.json",
            {"candidates": [*terminal, sealed]},
        )
        self.write_json(
            self.ledgers / "strategy_failure_memory.json",
            {
                "memory_fingerprint": "f" * 64,
                "terminal_candidates": terminal,
                "failure_clusters": [
                    {
                        "candidate_id": row["candidate_id"],
                        "classification": "ECONOMIC_REJECT",
                    }
                    for row in terminal
                ],
            },
        )
        self.write_json(
            self.ledgers / "multi_asset_factory_state_v7.json",
            {
                "research_input_state": {
                    "bnb_ohlcv_1h": {"ready": True},
                    "bnb_mark_1h": {"ready": True},
                    "bnb_microstructure_1h": {"ready": True},
                }
            },
        )
        capabilities = [
            "futures_microstructure_sidecar_v1123_38",
            "microstructure_source_quality_proof_v1123_38",
            "microstructure_dataset_manifest_sha256_v1123_37",
            "freqtrade_python_module_launcher_v1123_39",
        ]
        now = datetime.now(timezone.utc).isoformat()
        self.write_json(
            self.ledgers / "latest_node_state.json",
            {
                "workers": {
                    node: {
                        "node_id": node,
                        "last_seen": now,
                        "worker_version": "V1.1.23.45",
                        "package_hash": "package-sha",
                        "capabilities": capabilities,
                        "current_task": None,
                    }
                    for node in ("local-01", "local-02")
                }
            },
        )
        self.write_json(
            self.ledgers / "usdm_microstructure_1h_state.json",
            {"state_sha256": "a" * 64},
        )
        start = datetime(2026, 6, 17, tzinfo=timezone.utc)
        path = self.ledgers / "usdm_microstructure_1h.jsonl"
        rows = []
        for index in range(600):
            timestamp = int((start + timedelta(hours=index)).timestamp() * 1000)
            event = index >= 180 and index % 24 == 0
            flow = math.exp(2.0 if (index // 24) % 2 else -2.0) if event else 1.0
            open_interest = 78.0 if event else 100.0
            rows.extend([
                {
                    "pair": "BNB/USDT:USDT",
                    "metric": "taker_buy_sell",
                    "timestamp_ms": timestamp,
                    "values": {"buySellRatio": flow},
                },
                {
                    "pair": "BNB/USDT:USDT",
                    "metric": "open_interest",
                    "timestamp_ms": timestamp,
                    "values": {"sumOpenInterestValue": open_interest},
                },
                {
                    "pair": "BNB/USDT:USDT",
                    "metric": "basis",
                    "timestamp_ms": timestamp,
                    "values": {"basisRate": 0.0002 if event else 0.0},
                },
            ])
        path.write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )

    def new_card(self, state):
        return next(
            row for row in state["cards"]
            if row["candidate_id"]
            == "bnb_flow_oi_deleveraging_exhaustion_reversal_v1"
        )

    def test_four_layer_identity_blocks_cosmetic_parameter_and_asset_fakes(self):
        dag = {
            "name": "first-display-name",
            "signals": [
                {"id": "flow", "source": "taker_buy_sell_ratio", "transform": ["lag_1", "log"]},
                {"id": "oi", "source": "open_interest_value", "transform": ["lag_1", "pct_change_12"]},
            ],
            "relation": {"operator": "flow_and_oi"},
            "direction": "inverse_flow_sign",
            "response": "exhaustion_reversal",
            "regime": "deleveraging",
            "exit": "normalization",
        }
        renamed = copy.deepcopy(dag)
        renamed["name"] = "renamed-copy"
        renamed["signals"][0]["id"] = "renamed-node"
        first = self.compiler.build_typed_identity(
            dag,
            asset="BNB/USDT:USDT",
            thresholds={"flow_z": 1.0},
            knowledge_cutoff="20260711",
            cutoff_input_sha256="input-a",
            failure_condition_sha256="failure-a",
            evidence_gap="gap",
        )
        parameter_copy = self.compiler.build_typed_identity(
            renamed,
            asset="BNB/USDT:USDT",
            thresholds={"flow_z": 2.0},
            knowledge_cutoff="20260711",
            cutoff_input_sha256="input-a",
            failure_condition_sha256="failure-a",
            evidence_gap="gap",
        )
        asset_copy = self.compiler.build_typed_identity(
            renamed,
            asset="BTC/USDT:USDT",
            thresholds={"flow_z": 1.0},
            knowledge_cutoff="20260711",
            cutoff_input_sha256="input-a",
            failure_condition_sha256="failure-a",
            evidence_gap="gap",
        )
        self.assertEqual(
            first["mechanism_family_lineage_sha256"],
            parameter_copy["mechanism_family_lineage_sha256"],
        )
        self.assertNotEqual(
            first["mechanism_experiment_sha256"],
            parameter_copy["mechanism_experiment_sha256"],
        )
        self.assertEqual(
            first["mechanism_family_lineage_sha256"],
            asset_copy["mechanism_family_lineage_sha256"],
        )
        self.assertNotEqual(
            first["asset_instance_sha256"], asset_copy["asset_instance_sha256"]
        )

    def test_failure_conditioned_card_is_thick_cutoff_safe_and_selected(self):
        before = self.compiler.refresh(write=True)
        card = self.new_card(before)
        self.assertGreaterEqual(card["event_count"], 12)
        self.assertTrue(card["event_thickness_gate_passed"])
        self.assertTrue(card["data_gate_passed"])
        self.assertTrue(card["failure_condition_gate_passed"])
        self.assertTrue(card["eligible"])
        self.assertTrue(card["selected"])
        self.assertEqual(len(card["parent_failure_proof"]), 2)
        self.assertNotIn(
            "requires_terminal_candidates",
            card["mechanism_spec"],
        )
        self.assertEqual(
            before["microstructure_state_sha256"], "a" * 64
        )
        expected_existing = {
            "bnb_basis_dislocation_relative_value_reversion_v1",
            "bnb_taker_flow_imbalance_flow_persistence_v1",
            "bnb_open_interest_impulse_deleveraging_continuation_v1",
            self.positioning_id,
        }
        self.assertTrue(
            expected_existing.issubset(
                {row["candidate_id"] for row in before["cards"]}
            )
        )

        post_cutoff = self.ledgers / "usdm_microstructure_1h.jsonl"
        poison_time = int(datetime(2026, 7, 13, tzinfo=timezone.utc).timestamp() * 1000)
        with post_cutoff.open("a", encoding="utf-8") as handle:
            for index in range(40):
                timestamp = poison_time + index * 3_600_000
                handle.write(json.dumps({
                    "pair": "BNB/USDT:USDT",
                    "metric": "taker_buy_sell",
                    "timestamp_ms": timestamp,
                    "values": {"buySellRatio": math.exp(8)},
                }) + "\n")
                handle.write(json.dumps({
                    "pair": "BNB/USDT:USDT",
                    "metric": "open_interest",
                    "timestamp_ms": timestamp,
                    "values": {"sumOpenInterestValue": 1.0},
                }) + "\n")
        after = self.compiler.build_state()
        after_card = self.new_card(after)
        self.assertEqual(card["event_count"], after_card["event_count"])
        self.assertEqual(card["cutoff_input_sha256"], after_card["cutoff_input_sha256"])
        self.assertEqual(
            card["mechanism_experiment_sha256"],
            after_card["mechanism_experiment_sha256"],
        )
        self.assertGreater(
            after["input_diagnostics"]["rows_excluded_after_cutoff"], 0
        )

    def test_proposer_preserves_data_gate_and_fixed_interpreter_card(self):
        state = self.compiler.refresh(write=True)
        self.proposer.OPPORTUNITY_COMPILER_STATE = self.compiler.STATE
        market = self.compiler.read_json(self.compiler.MARKET_STATE)
        blueprints = self.proposer.mechanism_blueprints(market)
        observed = next(
            row for row in blueprints
            if row["candidate_id"]
            == "bnb_taker_flow_imbalance_flow_persistence_v1"
        )
        self.assertTrue(observed["data_gate_passed"])
        self.assertFalse(observed["compiler_eligible"])
        new = next(
            row for row in blueprints
            if row["candidate_id"]
            == "bnb_flow_oi_deleveraging_exhaustion_reversal_v1"
        )
        self.assertEqual(new["renderer"], "mechanism_composition_v4")
        self.assertEqual(
            new["mechanism_spec"]["grammar_version"],
            "typed_opportunity_compiler_v3",
        )
        self.assertEqual(
            (new["failure_conditioned_operator"] or {}).get("operator"),
            "invert_flow_when_positioning_contracts",
        )
        selected, _ = self.proposer.select_blueprint(
            {"terminal_candidates": [], "asset": "BNB/USDT:USDT"},
            self.compiler.read_json(self.compiler.CANDIDATE_STATE),
            {"recipes": []},
            market_state=market,
        )
        self.assertIsNotNone(selected)
        self.assertEqual(
            selected["candidate_id"],
            "bnb_flow_oi_deleveraging_exhaustion_reversal_v1",
        )
        import strategy_research_frontend

        frontend = importlib.reload(strategy_research_frontend)
        frontend.LEDGERS = self.ledgers
        recipe = self.proposer.recipe_from_blueprint(
            selected,
            {
                "memory_fingerprint": "f" * 64,
                "knowledge_cutoff": "20260711",
                "failure_clusters": [],
            },
        )
        source = frontend.render_mechanism_composition_v3(recipe)
        compile(source, recipe["artifact_file"], "exec")
        self.assertIn('ALPHA_PROFILE = \'flow_oi_deleveraging\'', source)
        self.assertIn('EXIT_PROFILE = \'flow_oi_normalization\'', source)
        self.assertEqual(
            recipe["generated_by"], "research_opportunity_compiler_v1"
        )
        self.assertTrue(state["sealed_oos_policy"]["post_cutoff_values_excluded_from_compilation"])

    def test_materialized_artifact_reserves_identity_without_spending_trial(self):
        initial = self.compiler.build_state()
        card = self.new_card(initial)
        candidate_state_path = self.ledgers / "strategy_family_candidate_state.json"
        candidate_state = self.compiler.read_json(candidate_state_path)
        candidate_state["candidates"].append({
            "candidate_id": card["candidate_id"],
            "stage": "DISCOVERY_READY",
            "execution_asset": "BNB/USDT:USDT",
            "mechanism_spec": card["mechanism_spec"],
            "mechanism_family_lineage_sha256": card[
                "mechanism_family_lineage_sha256"
            ],
            "evaluations": {},
        })
        self.write_json(candidate_state_path, candidate_state)

        reserved = self.new_card(self.compiler.build_state())
        self.assertFalse(reserved["eligible"])
        self.assertTrue(reserved["artifact_materialized"])
        self.assertFalse(reserved["economic_trial_observed"])
        self.assertTrue(reserved["mechanism_family_reserved"])
        self.assertEqual(reserved["family_trial_count"], 0)
        self.assertTrue(reserved["family_trial_budget_passed"])
        self.assertIn(
            "candidate_artifact_materialized_pending_lifecycle",
            reserved["blocked_reasons"],
        )
        self.assertNotIn(
            "mechanism_family_trial_budget_exhausted",
            reserved["blocked_reasons"],
        )

        candidate_state["candidates"][-1]["evaluations"] = {
            "discovery": {
                "canonical_execution_id": "execution-new-family",
                "evidence_ref": "evidence-new-family",
            }
        }
        self.write_json(candidate_state_path, candidate_state)
        observed = self.new_card(self.compiler.build_state())
        self.assertTrue(observed["economic_trial_observed"])
        self.assertEqual(observed["family_trial_count"], 1)
        self.assertFalse(observed["family_trial_budget_passed"])
        self.assertIn(
            "mechanism_family_trial_budget_exhausted",
            observed["blocked_reasons"],
        )

    def test_renamed_artifact_cannot_bypass_family_reservation(self):
        initial = self.compiler.build_state()
        card = self.new_card(initial)
        candidate_state_path = self.ledgers / "strategy_family_candidate_state.json"
        candidate_state = self.compiler.read_json(candidate_state_path)
        candidate_state["candidates"].append({
            "candidate_id": "renamed-copy-with-same-economics",
            "stage": "DISCOVERY_READY",
            "execution_asset": "BNB/USDT:USDT",
            "mechanism_spec": card["mechanism_spec"],
            "mechanism_family_lineage_sha256": card[
                "mechanism_family_lineage_sha256"
            ],
            "evaluations": {},
        })
        self.write_json(candidate_state_path, candidate_state)

        reserved = self.new_card(self.compiler.build_state())
        self.assertFalse(reserved["artifact_materialized"])
        self.assertFalse(reserved["economic_trial_observed"])
        self.assertTrue(reserved["mechanism_family_reserved"])
        self.assertEqual(reserved["family_trial_count"], 0)
        self.assertIn(
            "mechanism_family_reserved_by_materialized_artifact",
            reserved["blocked_reasons"],
        )


if __name__ == "__main__":
    unittest.main()
