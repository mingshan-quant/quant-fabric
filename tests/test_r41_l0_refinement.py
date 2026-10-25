"""Pure selector/native-call glue. All test identities and metrics synthetic."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import l0_vectorized_v1 as L
from producer import l0_refinement_v1 as R


class Native:
    """Tracing double; actual pinned S/H are independently checked at handoff."""
    calls = []
    @staticmethod
    def frozen_row(family):
        return {"param_id": {"trend": "P1", "mean_reversion": "MR1", "breakout": "BO1"}[family],
                "ema_fast": 8, "ema_slow": 24, "minimal_roi": "0.015", "stoploss": "-0.030"}
    @classmethod
    def render(cls, row, alias):
        cls.calls.append(("render", alias))
        return json.dumps({"row": row, "alias": alias}, sort_keys=True)
    @classmethod
    def mechanism_semantic_hash(cls, source):
        cls.calls.append(("mechanism", None)); return L._hash(json.loads(source)["row"])
    @staticmethod
    def semantic_hash(source): return L._hash(["native_AST", json.loads(source)["row"]])
    @staticmethod
    def candidate_identity_key(pair, value): return L._hash({"pair": pair, "strategy_semantic_sha256": value})
    @staticmethod
    def digest(raw): return L._hash(raw)


class Refinement(unittest.TestCase):
    def setUp(self):
        Native.calls = []
        self.policy = R.freeze_selector("1" * 64)
        self.rows = [{**row, "entry_signal_bars": 20+i % 9, "exit_signal_bars": 12+i % 7}
                     for i, row in enumerate(L.candidates(L.freeze_plan(limit=300)))]
        self.basis = {"pair": L.PAIRS[0], "timeframe": "1h", "timerange": "20250601-20260228",
                      "engine_version": "2026.9", "data_sha256": {"SYNTHETIC": "2" * 64},
                      "config_sha256": "3" * 64, "evaluation_sha256": "4" * 64, "costs_sha256": "5" * 64}
    def select(self, **changes):
        args = dict(rows=self.rows, frozen_policy=self.policy, seen_native_pair_keys=set(),
                    supply=Native, history=Native, actual_parent_plan_id="6" * 64,
                    basis=self.basis, l0_run_id="7" * 64, source_kind="PRODUCTION_HISTORY")
        return R.select_next(**{**args, **changes})
    def test_native_calls_not_operator_id_and_pair_identity_distinct(self):
        row = self.rows[0]; mapped = R.native_identity(row, supply=Native, history=Native)
        self.assertTrue(any(x[0] == "render" for x in Native.calls))
        self.assertTrue(any(x[0] == "mechanism" for x in Native.calls))
        self.assertNotEqual(mapped["native_mechanism_semantic_sha256"], row["candidate_id"])
        other = {**row, "pair": L.PAIRS[1]}; other["candidate_id"] = L.candidate_identity(other)
        mapped_other = R.native_identity(other, supply=Native, history=Native)
        self.assertEqual(mapped["native_mechanism_semantic_sha256"], mapped_other["native_mechanism_semantic_sha256"])
        self.assertNotEqual(mapped["native_mechanism_pair_key"], mapped_other["native_mechanism_pair_key"])
    def test_fifteen_btc_four_exploit_one_explore_per_family(self):
        result = self.select(); body = result["proposal"]
        self.assertEqual(result["state"], "PROPOSAL_ONLY_NOT_RESERVED")
        self.assertEqual(len(body["candidates"]), 15)
        self.assertEqual({row["pair"] for row in body["candidates"]}, {L.PAIRS[0]})
        self.assertEqual(len({row["native_mechanism_pair_key"] for row in body["candidates"]}), 15)
        for family in L.FAMILIES:
            rows = [row for row in body["candidates"] if row["family"] == family]
            self.assertEqual((len(rows), sum(row["selection"] == "EXPLORE" for row in rows)), (5, 1))
            for row in rows:
                self.assertEqual(row["source_sha256"], Native.digest(Native.render(row["frozen_row"], row["param_id"]).encode()))
        self.assertEqual(body["exploration_fraction"], "20%")
        self.assertEqual((body["batch_size"], body["safe_concurrency"]), (2, 1))
        self.assertEqual(sum(body["deferred_pair_results"].values()), 200)
        self.assertLess(len(L._raw(body)), 50000)
    def test_deterministic_order_and_no_prior_native_repeat(self):
        a = self.select(); b = self.select(rows=list(reversed(self.rows)))
        self.assertEqual(a, b)
        keys = {row["native_mechanism_pair_key"] for row in a["proposal"]["candidates"]}
        c = self.select(seen_native_pair_keys=keys)
        self.assertFalse(keys & {row["native_mechanism_pair_key"] for row in c["proposal"]["candidates"]})
    def test_diagnostic_or_changed_policy_and_unknown_seen_are_rejected(self):
        for kind in ("SYNTHETIC_CAPACITY", "REAL_HISTORY_FIXTURE"):
            with self.assertRaisesRegex(ValueError, "diagnostic_source"): self.select(source_kind=kind)
        altered = deepcopy(self.policy); altered["policy"]["candidate_count"] = 99
        with self.assertRaisesRegex(ValueError, "selector_changed"): self.select(frozen_policy=altered)
        with self.assertRaisesRegex(ValueError, "prior_native_identity_unknown"): self.select(seen_native_pair_keys={"unknown"})
    def test_missing_or_zero_results_cannot_fill_slots(self):
        rows = [{**row, "entry_signal_bars": 0} for row in self.rows]
        self.assertEqual(self.select(rows=rows)["state"], "INSUFFICIENT_UNTRIED_BTC_L0_SIGNALS")
        changed = deepcopy(self.rows); changed[0]["entry_signal_bars"] = None
        with self.assertRaisesRegex(ValueError, "signal_counts"): self.select(rows=changed)
    def test_parent_unknown_or_reservations_are_not_cleared(self):
        state = {"continuing_research": {"plan_id": "6" * 64, "state": "EXHAUSTED"},
                 "supply": {"jobs": [{"status": "FAILED", "history_stage_charges": {"old": {"cpu_seconds": 7200}}}]}}
        old = deepcopy(state); self.assertTrue(R.check_parent_terminal(state, actual_parent_plan_id="6" * 64)); self.assertEqual(state, old)
        for change in ({"status": "RECONCILE_REQUIRED"}, {"history_stage_reservation": {"unknown": True}}):
            bad = deepcopy(state); bad["supply"]["jobs"][0].update(change)
            with self.assertRaisesRegex(ValueError, "unresolved_no_recompute"): R.check_parent_terminal(bad, actual_parent_plan_id="6" * 64)
        state["continuing_research"]["state"] = "ACTIVE"
        with self.assertRaisesRegex(ValueError, "not_exhausted"): R.check_parent_terminal(state, actual_parent_plan_id="6" * 64)
    def test_state_bound_never_raises_limit_or_clears_history(self):
        state = {"old_unknown": "x" * 524288}; before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "COMPATIBLE_CLOSED_RECORD_READER"): R.check_state_bound(state)
        self.assertEqual(state, before)


if __name__ == "__main__": unittest.main()
