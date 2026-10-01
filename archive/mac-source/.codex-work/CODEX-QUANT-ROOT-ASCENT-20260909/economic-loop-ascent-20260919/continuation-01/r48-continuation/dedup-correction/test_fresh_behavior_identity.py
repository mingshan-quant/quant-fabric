import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import types
import unittest

import numpy as np
import pandas as pd

from fresh_behavior_identity import behavior_dsl, fresh_duplicate, _key

W = Path(__file__).resolve().parents[1]
DSL = W.parent / "resume-governance-r9/fresh/20260920T041628901830Z/10_scripts/deterministic_hypothesis_dsl.py"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


renderer = load_module("frozen_dsl_renderer", DSL)
legacy = load_module("frozen_supply_contract", W / "preimage/research_development_supply_contract.py")
new_raw = json.loads((W / "r10-child01-economic-raw.json").read_text())
NEW = next(v["execution_contract"] for v in new_raw["specs"].values() if "execution_contract" in v)
old_raw = json.loads((W / "economic-truth/raw-recomputation.json").read_text())
OLD = next(json.loads(v["text"])["execution_contract"] for k, v in old_raw["sources"].items()
           if "r9-child-01-run-01/" in k and k.endswith(".contract.json"))


def fixture():
    c = copy.deepcopy(NEW)
    c["features"] = [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": []}]
    c["signals"] = {"enter_long": {"op": "lt", "feature": "x", "value": -2},
                    "exit_long": {"op": "gte", "feature": "x", "value": 0}}
    return c


def real_renderer(c):
    # Execute the actual generated methods, without importing Freqtrade or any
    # service. No evaluator reimplementation and no external data/network.
    source = renderer.render_strategy_source("ProofStrategy", c)
    cls = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef))
    selected = [n for n in cls.body if isinstance(n, ast.FunctionDef) and
                n.name in {"_source_series", "_transform", "_condition", "populate_indicators"}]
    module = ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[]))
    scope = {"np": np, "pd": pd, "DataFrame": pd.DataFrame}
    exec(compile(module, str(DSL) + ":generated-methods", "exec"), scope)
    obj = types.SimpleNamespace(DSL_CONTRACT=c)
    for n in selected:
        setattr(obj, n.name, types.MethodType(scope[n.name], obj))
    return obj


def signal_values(c, values, condition=None):
    obj = real_renderer(c)
    df = pd.DataFrame({"x": values})
    return obj._condition(df, condition or c["signals"]["enter_long"]).tolist()


class BehaviorTests(unittest.TestCase):
    def test_alias_and_chained_transforms(self):
        a = fixture()
        a["features"][0]["transforms"] = [{"op": "difference", "periods": 2}, {"op": "abs"}]
        b = fixture()
        b["features"] = [
            {"name": "base", "source": a["features"][0]["source"], "transforms": []},
            {"name": "delta", "source": {"kind": "feature", "feature": "base"}, "transforms": [{"op": "difference", "periods": 2}]},
            {"name": "x", "source": {"kind": "feature", "feature": "delta"}, "transforms": [{"op": "abs"}]},
        ]
        self.assertEqual(behavior_dsl(a), behavior_dsl(b))
        self.assertNotEqual(legacy.semantic_dsl(a), legacy.semantic_dsl(b))
        df = pd.DataFrame({"close": [1., 2., float("inf"), float("nan"), 7., 3., 4.]})
        pd.testing.assert_series_equal(real_renderer(a).populate_indicators(df.copy(), {})["x"],
                                       real_renderer(b).populate_indicators(df.copy(), {})["x"])

    def test_unused_arithmetic_and_no_global_finite_gate(self):
        a, b = fixture(), fixture()
        b["features"].append({"name": "dead", "source": {"kind": "feature", "feature": "x"},
                              "transforms": [{"op": "rolling_std", "window": 90}]})
        self.assertEqual(behavior_dsl(a), behavior_dsl(b))
        df = real_renderer(b).populate_indicators(pd.DataFrame({"close": [-3., -3., -3.]}), {})
        self.assertTrue(df["dead"].isna().all())
        self.assertEqual(real_renderer(b)._condition(df, b["signals"]["enter_long"]).tolist(), [False, True, True])

    def test_dead_external_source_remains_dependency(self):
        a, b = fixture(), fixture()
        b["features"].append({"name": "dead", "source": {"kind": "sidecar", "field": "funding", "lag_buckets": 1}})
        self.assertNotEqual(behavior_dsl(a), behavior_dsl(b))

    def test_boolean_flatten_order_idempotence(self):
        for op in ("all", "any"):
            a, b = fixture(), fixture()
            x = {"op": "gte", "feature": "x", "value": -3}
            y = {"op": "lt", "feature": "x", "value": 2}
            a["signals"]["enter_long"] = {"op": op, "args": [x, y]}
            b["signals"]["enter_long"] = {"op": op, "args": [y, {"op": op, "args": [x, y]}]}
            self.assertEqual(behavior_dsl(a), behavior_dsl(b))

    def test_finite_guard_only_when_proven_by_actual_renderer(self):
        values = [float("nan"), -float("inf"), float("inf"), -2., -1., 0., 1., 2.]
        values += [random.Random(i).uniform(-100, 100) for i in range(100)]
        finite = {"op": "is_finite", "feature": "x"}
        for condition in [
            {"op": "eq", "feature": "x", "value": 0},
            {"op": "all", "args": [{"op": "gte", "feature": "x", "value": -2}, {"op": "lt", "feature": "x", "value": 2}]},
        ]:
            a, b = fixture(), fixture()
            a["signals"]["enter_long"] = condition
            b["signals"]["enter_long"] = {"op": "all", "args": [condition, finite]}
            self.assertEqual(behavior_dsl(a), behavior_dsl(b))
            self.assertEqual(signal_values(a, values), signal_values(b, values))

    def test_one_sided_infinity_guard_is_not_removed(self):
        values = [-float("inf"), float("inf"), float("nan"), -2., 2.]
        for op in ("lt", "lte", "gt", "gte"):
            a, b = fixture(), fixture()
            a["signals"]["enter_long"] = {"op": op, "feature": "x", "value": 0}
            b["signals"]["enter_long"] = {"op": "all", "args": [a["signals"]["enter_long"], {"op": "is_finite", "feature": "x"}]}
            self.assertNotEqual(behavior_dsl(a), behavior_dsl(b))
            self.assertNotEqual(signal_values(a, values), signal_values(b, values))

    def test_any_and_negation_do_not_imply_finiteness(self):
        for condition in [
            {"op": "not", "arg": {"op": "eq", "feature": "x", "value": 0}},
            {"op": "any", "args": [{"op": "gte", "feature": "x", "value": -2}, {"op": "lte", "feature": "x", "value": 2}]},
        ]:
            a, b = fixture(), fixture()
            a["signals"]["enter_long"] = condition
            b["signals"]["enter_long"] = {"op": "all", "args": [condition, {"op": "is_finite", "feature": "x"}]}
            self.assertNotEqual(behavior_dsl(a), behavior_dsl(b))

    def test_threshold_exit_risk_time_and_strictness_retained(self):
        a = fixture()
        mutations = [lambda c: c["signals"]["enter_long"].update(op="lte"),
                     lambda c: c["signals"]["enter_long"].update(value=-3),
                     lambda c: c["signals"]["exit_long"].update(value=1),
                     lambda c: c["risk"].update(stoploss=-0.1),
                     lambda c: c.update(startup_candle_count=241),
                     lambda c: c["features"][0]["source"].update(lag_buckets=2),
                     lambda c: c.update(timerange="different-window"),
                     lambda c: c.update(schema_version="deterministic_hypothesis_dsl_v1")]
        for mutate in mutations:
            b = copy.deepcopy(a)
            mutate(b)
            self.assertNotEqual(behavior_dsl(a), behavior_dsl(b))

    def test_transform_order_and_multiply_dependency(self):
        a = fixture()
        a["features"][0]["transforms"] = [{"op": "abs"}, {"op": "difference", "periods": 1}]
        b = copy.deepcopy(a)
        b["features"][0]["transforms"].reverse()
        self.assertNotEqual(behavior_dsl(a), behavior_dsl(b))
        a = fixture()
        a["features"].insert(0, {"name": "other", "source": {"kind": "candle", "column": "volume", "lag_buckets": 1}})
        a["features"][1]["transforms"] = [{"op": "multiply", "feature": "other"}]
        b = copy.deepcopy(a)
        b["features"][0]["name"] = "renamed"
        b["features"][1]["transforms"][0]["feature"] = "renamed"
        self.assertEqual(behavior_dsl(a), behavior_dsl(b))
        b["features"][0]["source"]["lag_buckets"] = 2
        self.assertNotEqual(behavior_dsl(a), behavior_dsl(b))

    def test_known_transform_defaults(self):
        a, b = fixture(), fixture()
        a["features"][0]["transforms"] = [{"op": "rolling_z", "window": 90}]
        b["features"][0]["transforms"] = [{"op": "rolling_z", "window": 90, "min_periods": 90, "baseline_lag": 1}]
        self.assertEqual(behavior_dsl(a), behavior_dsl(b))

    def test_actual_renderer_all_normalized_transform_defaults(self):
        cases = [
            ({"op": op, "window": 3}, {"op": op, "window": 3, "min_periods": 3,
                                      "baseline_lag": 1 if op == "rolling_z" else 0})
            for op in ("rolling_mean", "rolling_std", "rolling_z")
        ] + [({"op": "log"}, {"op": "log", "floor": 1e-12}),
             ({"op": "clip", "lower": -1}, {"op": "clip", "lower": -1, "upper": None}),
             ({"op": "clip", "upper": 1}, {"op": "clip", "lower": None, "upper": 1})]
        frame = pd.DataFrame({"close": [1., 2., -1., 0., float("nan"), float("inf"),
                                         -float("inf"), 3., 4., 6., 2., 8., 3.]})
        for implicit, explicit in cases:
            with self.subTest(op=implicit):
                a, b = fixture(), fixture()
                a["features"][0]["transforms"] = [implicit]
                b["features"][0]["transforms"] = [explicit]
                a = renderer.validate_execution_contract(a)
                b = renderer.validate_execution_contract(b)
                self.assertEqual(behavior_dsl(a), behavior_dsl(b))
                pd.testing.assert_series_equal(
                    real_renderer(a).populate_indicators(frame.copy(), {})["x"],
                    real_renderer(b).populate_indicators(frame.copy(), {})["x"])

    def test_actual_history_schema_validation_before_identity(self):
        for contract in (OLD, NEW):
            before = copy.deepcopy(contract)
            validated = renderer.validate_execution_contract(contract)
            self.assertEqual(behavior_dsl(validated), behavior_dsl(contract))
            self.assertEqual(contract, before)

    def test_unsupported_cases_raise_without_fallback_or_mutation(self):
        cases = [
            (lambda c: c.update(schema_version="future_unknown_v99"), "unsupported_dsl_version"),
            (lambda c: c["features"][0]["source"].update(kind="unknown"), "unsupported_source"),
            (lambda c: c["features"][0]["source"].update(future_flag=True), "unsupported_fields"),
            (lambda c: c["signals"]["enter_long"].update(op="unknown"), "unsupported_condition"),
            (lambda c: c["signals"]["enter_long"].update(future_flag=True), "unsupported_fields"),
            (lambda c: c["features"][0].update(transforms=[{"op": "abs", "future_flag": True}]), "unsupported_fields"),
            (lambda c: c["features"].append(copy.deepcopy(c["features"][0])), "duplicate_feature"),
            (lambda c: c["signals"]["enter_long"].update(value=float("inf")), "nonfinite_contract_number"),
        ]
        for mutate, message in cases:
            c = fixture()
            mutate(c)
            before = copy.deepcopy(c)
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    fresh_duplicate(c, set(), visible_publication=False)
                self.assertEqual(c, before)

    def test_fixture_and_legacy_source_bytes_unchanged(self):
        expected = {
            DSL: "197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495",
            W / "preimage/research_development_supply_contract.py": "e9feb94df2c1edb226e0b7c751cbd69e3f400cb9a1bd6475c98d5cddb394acee",
            W / "r10-child01-economic-raw.json": "46178652f07b9c55fa444171616cc2b4cc0ac34e0baa99ebd09fc4630a7a91c5",
            W / "economic-truth/raw-recomputation.json": "6a9902d5511f7492b862cffec9e0dde5fbb38470c2eba9c1b2ab9d1161de68d2",
        }
        for path, digest in expected.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, str(path))

    def test_no_mutation_legacy_frozen_keys_and_real_r9_r10_distinct(self):
        for c, expected in [(OLD, "4acc1e8ba1af65a121382bbf19d73d11cc5a1d6997ca4db4fd035258a2e5ba00"),
                            (NEW, "be684858ea3285f19eb93ba73d8ffb65ce45adfe7e880da030490fd7f793ebc0")]:
            before = copy.deepcopy(c)
            self.assertEqual(legacy.digest(legacy.semantic_dsl(c)), expected)
            behavior_dsl(c)
            self.assertEqual(c, before)
            self.assertEqual(legacy.digest(legacy.semantic_dsl(c)), expected)
        self.assertNotEqual(behavior_dsl(OLD), behavior_dsl(NEW))

    def test_fresh_only_observed_keys_and_publication_exemption(self):
        c = fixture()
        keys = {_key(behavior_dsl(c))}
        self.assertTrue(fresh_duplicate(c, keys, visible_publication=False))
        self.assertFalse(fresh_duplicate(c, set(), visible_publication=False))
        self.assertFalse(fresh_duplicate(None, keys, visible_publication=True))
        with self.assertRaises(ValueError):
            fresh_duplicate(c, keys, visible_publication=None)

    def test_unknown_fields_reference_and_shadow_fail_closed(self):
        for mutate in [lambda c: c["features"][0].update(future_semantics=True),
                       lambda c: c["features"][0].update(name="volume"),
                       lambda c: c["features"][0].update(source={"kind": "feature", "feature": "not_prior"}),
                       lambda c: c["features"][0].update(transforms=[{"op": "unknown"}])]:
            c = fixture()
            mutate(c)
            with self.assertRaises((ValueError, KeyError)):
                behavior_dsl(c)


if __name__ == "__main__":
    unittest.main(verbosity=2)
