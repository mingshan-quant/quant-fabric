#!/usr/bin/env python3
"""Builder-side tests for EC_1 counting semantics and EC_2 wait diagnosis."""

import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


controller = load_module("v81_information_gain_controller")
detector = load_module("research_supply_starvation_detector")
attention = load_module("owner_attention_gate")


def event(operator_id, timestamp_ms):
    return {
        "timestamp_ms": timestamp_ms,
        "operator_candidates": [operator_id],
        "event_sign": 1,
        "relative_basis_z": 1.25,
        "relative_taker_flow_z": 1.5,
        "relative_oi_change_z": -0.5,
        "lagged_relative_return_z": 0.8,
    }


def metadata_for(events):
    cutoff = max(int(row["timestamp_ms"]) for row in events)
    basis = controller.build_sample_count_basis(events, cutoff, "test-dataset")
    return {
        "dataset_sha256": "test-dataset",
        "sample_count_basis": basis,
        "event_counts": basis["effective_observed_counts"],
    }


def controller_state(events, phase_started_at):
    metadata = metadata_for(events)
    return {
        "phase": "ORTHOGONAL_SAMPLE_WAIT",
        "phase_started_at": phase_started_at,
        "metadata": metadata,
        "orthogonal_frontier": {},
        "family_trials": [{"operator_id": "cross_asset_basis_crowding", "recorded_at": phase_started_at}],
    }


class CountingBasisTests(unittest.TestCase):
    def test_59_valid_flow_events_is_not_eligible(self):
        events = [event("cross_asset_flow_crowding", 1_000_000 + index) for index in range(59)]
        state = controller_state(events, "2026-08-20T00:00:00+00:00")
        wait = controller.sample_wait_snapshot(state)
        self.assertEqual(wait["remaining_operator_event_counts"]["cross_asset_flow_crowding"], 59)
        self.assertNotIn("cross_asset_flow_crowding", wait["ready_operator_ids"])
        self.assertEqual(wait["status"], "INSUFFICIENT_VALID_HISTORY")

    def test_60_valid_flow_events_is_trial_eligible_while_deleveraging_is_not(self):
        events = [event("cross_asset_flow_crowding", 2_000_000 + index) for index in range(60)]
        events.extend(event("cross_asset_deleveraging", 3_000_000 + index) for index in range(51))
        state = controller_state(events, "2026-08-20T00:00:00+00:00")
        wait = controller.sample_wait_snapshot(state)
        self.assertIn("cross_asset_flow_crowding", wait["ready_operator_ids"])
        self.assertNotIn("cross_asset_deleveraging", wait["ready_operator_ids"])
        self.assertEqual(wait["status"], "TRIAL_ELIGIBLE")
        self.assertEqual(wait["eligibility"]["cross_asset_flow_crowding"]["required_count"], 60)
        self.assertEqual(wait["eligibility"]["cross_asset_deleveraging"]["effective_observed_count"], 51)

    def test_duplicate_observation_cannot_promote_count(self):
        events = [event("cross_asset_flow_crowding", 4_000_000 + index) for index in range(59)]
        events.append(dict(events[0]))
        basis = controller.build_sample_count_basis(
            events,
            max(int(row["timestamp_ms"]) for row in events),
            "test-dataset",
        )
        self.assertEqual(basis["effective_observed_counts"]["cross_asset_flow_crowding"], 59)
        self.assertEqual(basis["history_scope"]["duplicate_rows_removed"], 1)
        self.assertFalse(basis["eligibility"]["cross_asset_flow_crowding"])

    def test_completed_basis_reject_is_not_reopened(self):
        events = [event("cross_asset_basis_crowding", 5_000_000 + index) for index in range(80)]
        events.extend(event("cross_asset_flow_crowding", 6_000_000 + index) for index in range(60))
        state = controller_state(events, "2026-08-20T00:00:00+00:00")
        wait = controller.sample_wait_snapshot(state)
        self.assertNotIn("cross_asset_basis_crowding", wait["remaining_operator_ids"])
        self.assertEqual(wait["ready_operator_ids"], ["cross_asset_flow_crowding"])


class StarvationDetectorTests(unittest.TestCase):
    def make_root(self, events, phase_started_at, stale_data=False):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "14_ledgers").mkdir()
        (root / "04_reports").mkdir()
        data = root / "14_ledgers" / "usdm_microstructure_1h.jsonl"
        data.write_text("{}\n", encoding="utf-8")
        if stale_data:
            old = (datetime.now(timezone.utc) - timedelta(hours=4)).timestamp()
            os.utime(data, (old, old))
        payload = controller_state(events, phase_started_at)
        payload["orthogonal_frontier"] = controller.sample_wait_snapshot(payload)
        (root / "14_ledgers" / "v81_information_gain_state.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        return temporary, root

    @staticmethod
    def inputs():
        return {
            "information_gain": {"status": "ORTHOGONAL_SAMPLE_WAIT"},
            "task_state": {"active_count": 0},
            "worker_gates": {"local-01": {"decision": "ALLOW", "dispatch_eligible": True}},
            "compiler_state": {"cards": [{"already_observed": True}]},
            "candidate_state": {"candidates": []},
        }

    def test_structural_starvation_requires_more_than_elapsed_time(self):
        events = [event("cross_asset_deleveraging", 7_000_000 + index) for index in range(51)]
        started = (datetime.now(timezone.utc) - timedelta(hours=96)).isoformat()
        temporary, root = self.make_root(events, started)
        with temporary:
            state = detector.assess_research_supply(root=root, **self.inputs())
        self.assertEqual(state["state"], "RESEARCH_SUPPLY_STARVATION")
        self.assertTrue(state["owner_attention_required"])
        self.assertEqual(state["automatic_task_generation"], "FORBIDDEN_BY_DETECTOR")

    def test_healthy_wait_is_silent(self):
        events = [event("cross_asset_deleveraging", 8_000_000 + index) for index in range(51)]
        started = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        temporary, root = self.make_root(events, started)
        with temporary:
            state = detector.assess_research_supply(root=root, **self.inputs())
        self.assertEqual(state["state"], "HEALTHY_EVIDENCE_WAIT")
        self.assertFalse(state["owner_attention_required"])

    def test_trial_eligible_is_not_starvation(self):
        events = [event("cross_asset_flow_crowding", 9_000_000 + index) for index in range(60)]
        started = (datetime.now(timezone.utc) - timedelta(hours=96)).isoformat()
        temporary, root = self.make_root(events, started)
        with temporary:
            state = detector.assess_research_supply(root=root, **self.inputs())
        self.assertEqual(state["state"], "TRIAL_ELIGIBLE")
        self.assertFalse(state["owner_attention_required"])

    def test_stale_data_is_not_misclassified_as_discovery_starvation(self):
        events = [event("cross_asset_deleveraging", 10_000_000 + index) for index in range(51)]
        started = (datetime.now(timezone.utc) - timedelta(hours=96)).isoformat()
        temporary, root = self.make_root(events, started, stale_data=True)
        with temporary:
            state = detector.assess_research_supply(root=root, **self.inputs())
        self.assertEqual(state["state"], "DATA_FRESHNESS_BLOCKED")
        self.assertFalse(state["owner_attention_required"])


class AttentionGateTests(unittest.TestCase):
    def test_starvation_transition_is_attention_but_healthy_wait_is_silent(self):
        starvation = "AUTONOMY_READ_ONLY_ALERT mode=LOW_COST_WAIT research_supply_state=RESEARCH_SUPPLY_STARVATION research_supply_attention=true"
        healthy = "AUTONOMY_READ_ONLY_ALERT mode=LOW_COST_WAIT research_supply_state=HEALTHY_EVIDENCE_WAIT research_supply_attention=false"
        eligible = "AUTONOMY_READ_ONLY_ALERT mode=ACTIVE_RESEARCH_READY research_supply_state=TRIAL_ELIGIBLE research_supply_attention=false"
        self.assertEqual(attention.severity(starvation, "autonomy"), "ATTENTION")
        self.assertEqual(attention.severity(healthy, "autonomy"), "NORMAL_WAIT")
        self.assertEqual(attention.severity(eligible, "autonomy"), "NORMAL_WAIT")


if __name__ == "__main__":
    unittest.main(verbosity=2)
