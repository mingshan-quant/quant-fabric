"""Deterministic planning/strategy-contract tests; no Freqtrade or business run."""
import ast
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str((HERE / ("core" if (HERE / "core").is_dir() else "producer/windows_runtime")) / 'producer'))
import historical_research_v1 as H

SOURCE = os.environ.get("QF_R41_SUPPLY_SOURCE", str((HERE / ("core" if (HERE / "core").is_dir() else "producer/windows_runtime")) / 'producer/supply_core.py'))
spec = importlib.util.spec_from_file_location("actual_supply_core", SOURCE)
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


def data(pair):
    # Synthetic identities are never returned as production evidence.
    row = {"interval_sha256": "ab" * 32, "rows": 6000, "complete": True,
           "closed": True, "fabricated": False}
    return {"pair": pair, "timeframe": "1h", "interval": H.IS_RANGE,
            "preheat_hours": 240, **{k: dict(row) for k in ("futures", "mark", "funding_rate")}}


def tree_function(source, name):
    klass = next(x for x in ast.parse(source).body if isinstance(x, ast.ClassDef))
    return next(x for x in klass.body if isinstance(x, ast.FunctionDef) and x.name == name)


class Vec:
    def __init__(self, values): self.values = list(values)
    def binary(self, other, fn):
        b = other.values if isinstance(other, Vec) else [other] * len(self.values)
        return Vec(False if a is None or c is None else fn(a, c) for a, c in zip(self.values, b))
    def __gt__(self, x): return self.binary(x, lambda a, b: a > b)
    def __lt__(self, x): return self.binary(x, lambda a, b: a < b)
    def __ge__(self, x): return self.binary(x, lambda a, b: a >= b)
    def __le__(self, x): return self.binary(x, lambda a, b: a <= b)
    def __mul__(self, x): return self.binary(x, lambda a, b: a * b)
    def __and__(self, x): return self.binary(x, lambda a, b: a and b)
    def __invert__(self): return Vec(not x for x in self.values)
    def fillna(self, value): return Vec(value if x is None else x for x in self.values)
    def shift(self, amount): return Vec([None] * amount + self.values[:-amount])


class Loc:
    def __init__(self, frame): self.frame = frame
    def __setitem__(self, key, value):
        mask, column = key
        old = self.frame.columns.setdefault(column, [0] * self.frame.length)
        flags = [True] * self.frame.length if isinstance(mask, slice) else mask.values
        self.frame.columns[column] = [value if flag else prior for prior, flag in zip(old, flags)]


class Frame:
    def __init__(self, columns):
        self.columns = deepcopy(columns)
        self.length = len(next(iter(columns.values())))
        self.loc = Loc(self)
    def __getitem__(self, key): return Vec(self.columns[key])


def execute_entry(source, columns):
    function = tree_function(source, "populate_entry_trend")
    namespace = {"DataFrame": Frame}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])), "<entry-contract>", "exec"), namespace)
    frame = Frame(columns)
    namespace[function.name](SimpleNamespace(rsi_buy=30), frame, {})
    return frame.columns["enter_long"]


class HistoricalTests(unittest.TestCase):
    costs = {"fee_declared": 0.0005, "funding_rate": "ORIGINAL_SOURCE_UNKNOWN_ATTESTATION"}

    def plan(self, pairs=H.PAIRS, **kw):
        return H.candidate_specs({p: data(p) for p in pairs}, self.costs, "2026.9", S.render, **kw)

    def test_five_fold_boundary_and_no_future_training(self):
        result = H.folds()
        self.assertEqual(len(result), 5)
        for fold in result:
            self.assertEqual(fold["train_interval"].split("-")[1], fold["validation_interval"].split("-")[0])
            self.assertEqual(fold["parameter_fit"], "NONE_FROZEN_MECHANISM")
        self.assertEqual(result[-1]["validation_interval"].split("-")[1], "20260228")
        with self.assertRaisesRegex(ValueError, "not_preregistered"):
            H.folds(H.OLD_OOS)

    def test_bounded_inventory_no_false_novel_controls(self):
        plan = self.plan()
        self.assertEqual(len(plan["candidates"]), 36)
        self.assertEqual(len({r["question_key"] for r in plan["candidates"]}), 36)
        self.assertEqual(len({r["param_id"] for r in plan["candidates"]}), 36)
        novel = [r for r in plan["candidates"] if r["counts_as_new_candidate"]]
        self.assertEqual(len(novel), 27)
        btc = self.plan((H.PAIRS[0],))["candidates"]
        self.assertEqual(sum(r["counts_as_new_candidate"] for r in btc), 9)
        self.assertTrue(all(r["identity"]["economic_qualification"] == "NOT_EVALUATED" for r in btc))

    def test_seen_questions_never_regenerated_and_seen_candidates_not_renamed(self):
        initial = self.plan((H.PAIRS[0],))["candidates"]
        again = self.plan((H.PAIRS[0],), seen_questions=[r["question_key"] for r in initial])
        self.assertEqual(again["candidates"], [])
        seen = {r["candidate_identity_key"] for r in initial}
        recomputed = self.plan((H.PAIRS[0],), seen_candidate_keys=seen)
        self.assertFalse(any(r["counts_as_new_candidate"] for r in recomputed["candidates"]))

    def test_semantic_identity_ignores_class_alias_and_docstrings(self):
        a = S.render(H.frozen_row("trend"), "One")
        b = S.render(H.frozen_row("trend"), "Two")
        self.assertEqual(H.source_semantic_hash(a), H.source_semantic_hash(b))
        self.assertEqual(H.source_semantic_hash(a), S.semantic_hash(a))
        gated = H.render_gated_strategy(a, "trend", {"gate": "NONE"})
        self.assertEqual(H.mechanism_semantic_hash(a), H.mechanism_semantic_hash(gated))

    def test_cost_object_preserved_and_data_tail_excluded_from_question(self):
        inputs = {H.PAIRS[0]: data(H.PAIRS[0])}
        cost_before = deepcopy(self.costs)
        a = H.candidate_specs(inputs, self.costs, "2026.9", S.render)
        inputs[H.PAIRS[0]]["whole_file_tail_sha256"] = "ff" * 32
        b = H.candidate_specs(inputs, self.costs, "2026.9", S.render)
        self.assertEqual([r["question_key"] for r in a["candidates"]], [r["question_key"] for r in b["candidates"]])
        self.assertEqual(cost_before, self.costs)
        self.assertEqual(a["candidates"][0]["identity"]["costs"], self.costs)

    def test_data_failures_block_pair_no_inference_from_path(self):
        for mutation in ({"interval": H.OLD_OOS}, {"preheat_hours": 30}, {"timeframe": "5m"}):
            row = data(H.PAIRS[0]); row.update(mutation)
            with self.assertRaises(ValueError): H.validate_data_binding(row, H.PAIRS[0])
        for field, value in (("complete", False), ("closed", False), ("fabricated", True), ("rows", True), ("interval_sha256", 123)):
            row = data(H.PAIRS[0]); row["funding_rate"][field] = value
            with self.assertRaisesRegex(ValueError, "coverage_funding"):
                H.validate_data_binding(row, H.PAIRS[0])
        self.assertEqual(len(self.plan(())["waits"]), 3)

    def test_only_exact_frozen_engine_and_gate_are_accepted(self):
        with self.assertRaisesRegex(ValueError, "engine"):
            H.candidate_specs({}, self.costs, "2026.8", S.render)
        base = S.render(H.frozen_row("trend"), "Test")
        with self.assertRaisesRegex(ValueError, "gate_not_frozen"):
            H.render_gated_strategy(base, "trend", {"gate": "ADX_MIN", "adx_period": 14, "threshold": 21})

    def test_actual_three_family_exit_and_risk_parameters_unchanged(self):
        for family in H.FAMILIES:
            base = S.render(H.frozen_row(family), "Frozen")
            for gate in H.gate_variants(family):
                out = H.render_gated_strategy(base, family, gate)
                self.assertEqual(ast.dump(tree_function(base, "populate_exit_trend")), ast.dump(tree_function(out, "populate_exit_trend")))
                def risk(s):
                    c = next(x for x in ast.parse(s).body if isinstance(x, ast.ClassDef))
                    return [ast.dump(n) for n in c.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("minimal_roi", "stoploss", "timeframe", "can_short") for t in n.targets)]
                self.assertEqual(risk(base), risk(out))

    def test_gate_filters_existing_signal_only_and_missing_adx_is_closed(self):
        base = S.render(H.frozen_row("trend"), "TrendGate")
        gated = H.render_gated_strategy(base, "trend", H.gate_variants("trend")[1])
        columns = {"ema_fast": [2, 2, 2, 0], "ema_slow": [1, 1, 1, 1], "volume": [1] * 4,
                   "qf_history_adx": [19, 20, None, 99], "enter_long": [0] * 4}
        self.assertEqual(execute_entry(gated, columns), [0, 1, 0, 0])

    def test_mean_reversion_and_volume_confirmation_execute_on_actual_entry(self):
        mr = H.render_gated_strategy(S.render(H.frozen_row("mean_reversion"), "MRGate"), "mean_reversion", H.gate_variants("mean_reversion")[1])
        columns = {"rsi": [20, 20, 20], "close": [1] * 3, "bb_lower": [2] * 3, "qf_history_adx": [15, 16, None]}
        self.assertEqual(execute_entry(mr, columns), [1, 0, 0])
        bo = H.render_gated_strategy(S.render(H.frozen_row("breakout"), "BOGate"), "breakout", H.gate_variants("breakout")[1])
        columns = {"close": [3, 3, 3, 3], "high_n": [2] * 4, "volume": [100, 124, 125, 200], "qf_history_volume_mean": [100] * 4}
        self.assertEqual(execute_entry(bo, columns), [0, 0, 1, 1])


if __name__ == "__main__":
    unittest.main()
