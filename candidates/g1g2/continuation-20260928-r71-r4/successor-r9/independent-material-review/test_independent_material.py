"""Bounded offline review probes; not qualification or acceptance.

Only README-listed sources are loaded. Renderer checks inspect its actual emitted
AST, not a replacement implementation of pandas. Binding fixtures live in memory.
"""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
C = HERE.parent / "material-contract"
P = D / "transport-r4/bundle/g1g2-ascent-20260926/research/candidate"
R = D / "parentless-publication-r7/source/10_scripts"
PATHS = {
    "research_development_supply_contract": P / "research_development_supply_contract.py",
    "research_material_projection": P / "research_material_projection.py",
    "research_development_material_reopen": D.parent / "fresh-source/10_scripts/research_development_material_reopen.py",
    "research_proposal_interface": D / "successor-r8/shadow04/candidate/research_proposal_interface.py",
    "deterministic_hypothesis_dsl": R / "deterministic_hypothesis_dsl.py",
    "research_development_materializer": D / "parentless-publication-r7/candidate/research_development_materializer.py",
    "research_development_supply": D / "successor-r8/shadow04/candidate/research_development_supply.py",
    "research_material_contract": C / "research_material_contract.py",
}
ATTEMPTS = {"network": 0, "subprocess": 0, "write": 0}


def audit(event, args):
    kind = None
    if event.startswith("socket."):
        kind = "network"
    elif event in {"subprocess.Popen", "os.system", "os.posix_spawn"}:
        kind = "subprocess"
    elif event == "open":
        _, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            kind = "write"
    elif event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink"}:
        kind = "write"
    if kind:
        ATTEMPTS[kind] += 1
        raise RuntimeError("review forbids " + kind)


sys.addaudithook(audit)


def load(name):
    spec = importlib.util.spec_from_file_location(name, PATHS[name])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for name in ("research_development_supply_contract", "research_material_projection",
             "research_development_material_reopen", "research_proposal_interface",
             "deterministic_hypothesis_dsl", "research_material_contract"):
    load(name)
c = sys.modules["research_material_contract"]
legacy = c.legacy
dsl = sys.modules["deterministic_hypothesis_dsl"]
BASELINE = {name: c.sha(path.read_bytes()) for name, path in PATHS.items()}


def scope():
    return {"candle": ["open", "high", "low", "close", "volume"],
            "informative": [], "informative_pairs": [], "sidecars": [],
            "native_mark_and_funding": "mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only"}


def transform_ast(module=dsl, version="deterministic_hypothesis_dsl_v2"):
    value = legacy.fixture(scope())
    value["schema_version"] = version
    tree = ast.parse(module.render_strategy_source("IndependentProbe", value))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_transform")


def branch(op, module=dsl, version="deterministic_hypothesis_dsl_v2"):
    for node in transform_ast(module, version).body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            if ast.literal_eval(node.test.comparators[0]) == op:
                return node.body
    raise AssertionError(op)


def first_return(op):
    return ast.unparse(branch(op)[0].value)


def summary_inputs():
    rs = int(datetime(2025, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
    start, end = rs - 240 * c.HOUR, rs + 9744 * c.HOUR
    item = {"member_path": "ohlcv.json", "member_sha256": "1" * 64,
            "full_member_rows": -999, "rows": [[end - (48 - i) * c.HOUR, 1, 1, 1, 1, 1] for i in range(48)]}
    ref = {"path": "fixture", "sha256": "2" * 64}
    proof = {"projection": {"sample_class": c.SAMPLE, "time_semantics": {"no_fill": True},
                            "feature_scope": scope(), "ohlcv": item},
             "descriptor": {"source_inputs": {k: ref for k in ("bundle", "manifest", "task")},
                            "projection_reference": ref}}
    manifest = {"source_identity": "synthetic", "source_provenance": "synthetic", "producer_node": "fixture",
                "acquisition": {"acquired_at_utc": "2026-09-28T00:00:00Z"},
                "requested_window": {"start_inclusive_ms": start, "end_exclusive_ms": end},
                "components": [{"artifact_path": "ohlcv.json", "component": "ohlcv", "sha256": "1" * 64,
                                "expected_cadence_ms": c.HOUR, "timestamp_alignment": "exact",
                                "coverage": {"start_inclusive_ms": start, "end_exclusive_ms": end},
                                "source": {"synthetic": True}}]}
    return proof, manifest, {"params": {"timerange": "20250601-20260712"}}, {"max_lookback_bars": 240}


class ReviewTests(unittest.TestCase):
    def test_recorded_source_pins_match_current_bytes(self):
        record = json.loads((C / "test-results.json").read_bytes())
        for name, pin in record["source_pins"].items():
            self.assertEqual(PATHS[name], Path(pin["path"]))
            self.assertEqual(BASELINE[name], pin["sha256"])

    def test_log_floor_and_clip_are_real_renderer_math(self):
        self.assertEqual(first_return("log"), "np.log(series.clip(lower=float(transform.get('floor', 1e-12))))")
        self.assertEqual(first_return("clip"), "series.clip(lower=transform.get('lower'), upper=transform.get('upper'))")
        for row in ({"op": "log", "floor": 0}, {"op": "log", "floor": -1},
                    {"op": "clip"}, {"op": "clip", "lower": 2, "upper": 1}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                dsl._validate_transform(row, set(), "probe")
        dsl._validate_transform({"op": "clip", "lower": 0}, set(), "probe")

    def test_difference_and_pct_change_are_temporal_and_v2_has_no_fill(self):
        self.assertEqual(first_return("difference"), "series.diff(int(transform['periods']))")
        self.assertEqual(first_return("pct_change"), "series.pct_change(int(transform['periods']), fill_method=None)")
        v1 = ast.unparse(branch("pct_change", version="deterministic_hypothesis_dsl_v1")[0].value)
        self.assertEqual(v1, "series.pct_change(int(transform['periods']), fill_method='pad')")

    def test_rolling_z_prior_baseline_and_zero_scale(self):
        text = ast.unparse(transform_ast())
        self.assertIn("minimum = int(transform.get('min_periods', window))", text)
        self.assertIn("lag = int(transform.get('baseline_lag', 1 if op == 'rolling_z' else 0))", text)
        z = [ast.unparse(n) for n in branch("rolling_z")]
        self.assertEqual(z, ["mean = series.rolling(window, min_periods=minimum).mean().shift(lag)",
                             "scale = series.rolling(window, min_periods=minimum).std().shift(lag)",
                             "return (series - mean) / scale.replace(0, float('nan'))"])
        self.assertEqual(set(c.TRANSFORMS), dsl.ALLOWED_TRANSFORMS)

    def test_summary_counts_are_separate_and_not_trusted_row_count(self):
        result = c._summary(*summary_inputs())
        self.assertEqual(result["model_preview"]["projection_rows"], 48)
        cov = result["verified_archive_coverage"]
        self.assertEqual([cov[k] for k in ("research_bars", "startup_history_bars", "total_member_bars")],
                         [9744, 240, 9984])
        self.assertEqual(result["historical_as_of_revision_availability"], "NOT_PROVEN_BY_RETAINED_ARCHIVE")
        self.assertIn("general_prose_math_equivalence", result["coverage_does_not_prove"])

    def test_summary_rejects_bad_coverage_and_missing_mark(self):
        for mutation in ("sha", "alignment", "startup", "missing_mark", "no_fill", "policy"):
            p, m, t, limits = summary_inputs()
            if mutation == "sha":
                m["components"][0]["sha256"] = "9" * 64
            elif mutation == "alignment":
                m["components"][0]["timestamp_alignment"] = "filled"
            elif mutation == "startup":
                m["requested_window"]["start_inclusive_ms"] += c.HOUR
            elif mutation == "missing_mark":
                p["projection"]["feature_scope"]["informative"] = ["mark_close"]
            elif mutation == "no_fill":
                p["projection"]["time_semantics"]["no_fill"] = False
            else:
                limits["max_lookback_bars"] = 239
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                c._summary(p, m, t, limits)

    def test_verifier_fault_cannot_return_a_request(self):
        for fault in ("reference_hash", "timestamp_grid_gap_duplicate_or_future"):
            with patch.object(c, "verify_binding"), patch.object(c.reopen, "verify_initial_context", side_effect=ValueError(fault)), patch.object(c.projection, "build_initial_material_request") as build:
                with self.assertRaises(legacy.InterfaceDrift):
                    c.build_request(HERE, {c.KEY: {}}, 1, {}, [])
                build.assert_not_called()

    def test_unbound_entrypoints_delegate_without_new_validation(self):
        marker = object()
        for policy in ({}, {"proposal_interface": {"frozen": True}}):
            with patch.object(c, "verified_material") as verify, patch.object(legacy, "build_request", return_value=marker) as build, patch.object(legacy, "validate_received", return_value=marker) as receive:
                self.assertIs(c.build_request(None, policy, 1, {}, []), marker)
                self.assertIs(c.validate_received(None, policy, {}, None), marker)
                build.assert_called_once_with(None, policy, 1, {}, [])
                receive.assert_called_once_with(None, policy, {}, None)
                verify.assert_not_called()

    def test_exact07_frozen_task_encoding_unchanged(self):
        base = D / "successor-r9/handoff-r9-settlement-20260929"
        expected = json.loads((C / "test-results.json").read_bytes())["metrics"]["real07_source_hashes"]
        prefix = "sources/11_packages/research_supply/economic-loop-c01-governed-successor-07/"
        def read(suffix):
            raw = (base / (prefix + suffix)).read_bytes()
            self.assertEqual(c.sha(raw), expected[prefix + suffix])
            return json.loads(raw)
        policy = read("policy.json")
        self.assertNotIn(c.KEY, policy)
        for seq in ("001", "002"):
            request = read("requests/" + seq + "/request.json")
            context = request["context"]
            observations = [r for r in request["task"]["params"]["input_artifact"]["observations"]
                            if r.get("kind") != "frozen_material_projection"]
            task = c.projection.build_initial_material_request(policy, int(seq), context, observations,
                                                              legacy.grammar(context["material_projection"]["feature_scope"]))
            self.assertEqual(c.encoded(task), c.encoded(request["task"]))

    def test_template_dsl_binding_gap_reproducer(self):
        # Use only the unchanged materializer reader/loader functions. No complete
        # materialization, archive qualification, or external helper is invoked.
        tree = ast.parse(PATHS["research_development_materializer"].read_bytes())
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name in {"ref", "read_reference", "_dsl_module"}]
        mat = ModuleType("research_development_materializer")
        mat.__dict__.update(__file__=str(PATHS[mat.__name__]), Path=Path, re=re,
                            SHA=re.compile(r"[0-9a-f]{64}"), require=c.require,
                            sha=c.sha, importlib=__import__("importlib"))
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(PATHS[mat.__name__]), "exec"), mat.__dict__)
        root = HERE / "in-memory-package"
        files = {root / "10_scripts" / p.name: p.read_bytes() for p in PATHS.values()}
        original_read = Path.read_bytes
        original_file = Path.is_file
        original_stat = Path.stat
        def read(path):
            return files[path] if path in files else original_read(path)
        def stat(path, *args, **kwargs):
            return SimpleNamespace(st_size=len(files[path])) if path in files else original_stat(path, *args, **kwargs)
        def add(path, value):
            files[root / path] = c.encoded(value)
            return {"path": path, "sha256": c.sha(files[root / path])}
        modules = {"research_development_materializer": mat,
                   "research_development_supply": SimpleNamespace(__file__=str(PATHS["research_development_supply"]))}
        with patch.object(Path, "read_bytes", read), patch.object(Path, "is_file", lambda p: p in files or original_file(p)), patch.object(Path, "stat", stat), patch.dict(sys.modules, modules):
            policy = {"proposal_interface": add("interface.json", legacy.interface_descriptor(root)),
                      c.KEY: add("material.json", c.descriptor(root)), "risk_limits": {"max_lookback_bars": 240}}
            old = PATHS["deterministic_hypothesis_dsl"].read_bytes()
            altered = old.replace(b'return np.log(series.clip(lower=float(transform.get("floor", 1e-12))))', b'return series')
            self.assertNotEqual(old, altered)
            files[root / "alternate-dsl.py"] = altered
            policy["template"] = add("template.json", {"materializer": {"dsl_source": {
                "path": "alternate-dsl.py", "sha256": c.sha(altered)}}})
            proof = {"descriptor": {"source_inputs": {"task": add("task.json", {"params": {}}),
                                                      "manifest": add("manifest.json", {})}}}
            c.verify_binding(root, policy)
            with patch.object(c.reopen, "verify_initial_context", return_value=proof):
                actual_dsl, _, _, _ = legacy.validator_inputs(root, policy, {})
            self.assertEqual(ast.unparse(branch("log", module=actual_dsl)[0]), "return series")
            self.assertIn("log(max(x, floor))", c.TRANSFORMS["log"])
            # Negative control: drift in a listed source is rejected immediately.
            files[root / "10_scripts/research_material_contract.py"] += b"\n# source drift\n"
            with self.assertRaisesRegex(ValueError, "source_or_version_drift"):
                c.verify_binding(root, policy)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ReviewTests))
    unchanged = BASELINE == {name: c.sha(path.read_bytes()) for name, path in PATHS.items()}
    print(json.dumps({"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
                      "forbidden_attempts": ATTEMPTS, "reviewed_sources_unchanged": unchanged,
                      "candidate_sha256": BASELINE["research_material_contract"],
                      "real_source_qualification": "NOT_RUN", "native_pandas_execution": "NOT_RUN",
                      "not_acceptance": True}, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() and unchanged and not any(ATTEMPTS.values()) else 1)
