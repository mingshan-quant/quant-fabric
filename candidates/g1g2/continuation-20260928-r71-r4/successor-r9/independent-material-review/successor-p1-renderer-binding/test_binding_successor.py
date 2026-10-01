"""P1 delta review only. Preserve the predecessor and never qualify real sources."""
import ast
from contextlib import contextmanager
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent
spec = importlib.util.spec_from_file_location("predecessor_review_helpers", PREVIOUS / "test_independent_material.py")
old = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = old
spec.loader.exec_module(old)
c, legacy = old.c, old.legacy
EXPECTED_CANDIDATE = "16bd4e5dd776d235503dcc5508d76822c365a7ca6907ef4b8ac2f26600dfdd30"
PREVIOUS_CANDIDATE = "2b554a3611500c4a61f116e45bf41d2c6b74dfa22e33451421ea4c5f29c454a4"
PREVIOUS_PINS = {
    "REVIEW.md": "25ceac35e7f664e8645ddabdfcd2841ba1d2c6f60e30e6ba990acf0b1dd0f929",
    "test_independent_material.py": "e0a15f8ca6bfbb59753498a51bc4ac8ae023767fd3a203d45001481db563d6de",
}


@contextmanager
def fixture(mode="matching", renderer_path="10_scripts/deterministic_hypothesis_dsl.py"):
    # Same component-level fixture as the predecessor. Only the original
    # materializer reader/loader functions execute, never full materialization.
    path = old.PATHS["research_development_materializer"]
    tree = ast.parse(path.read_bytes())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name in {"ref", "read_reference", "_dsl_module"}]
    mat = ModuleType("research_development_materializer")
    mat.__dict__.update(__file__=str(path), Path=Path, re=re,
                        SHA=re.compile(r"[0-9a-f]{64}"), require=c.require,
                        sha=c.sha, importlib=__import__("importlib"))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), mat.__dict__)
    root = HERE / "in-memory-package"
    files = {root / "10_scripts" / p.name: p.read_bytes() for p in old.PATHS.values()}
    source = old.PATHS["deterministic_hypothesis_dsl"].read_bytes()
    altered = source.replace(b'return np.log(series.clip(lower=float(transform.get("floor", 1e-12))))', b'return series')
    assert source != altered
    raw = altered if mode in {"mismatched", "forged_hash"} else source
    files[root / renderer_path] = raw
    original_read, original_file, original_stat = Path.read_bytes, Path.is_file, Path.stat

    def read(path):
        return files[path] if path in files else original_read(path)

    def stat(path, *args, **kwargs):
        return SimpleNamespace(st_size=len(files[path])) if path in files else original_stat(path, *args, **kwargs)

    def add(path, value):
        files[root / path] = c.encoded(value)
        return {"path": path, "sha256": c.sha(files[root / path])}

    modules = {"research_development_materializer": mat,
               "research_development_supply": SimpleNamespace(__file__=str(old.PATHS["research_development_supply"]))}
    with patch.object(Path, "read_bytes", read), patch.object(Path, "is_file", lambda p: p in files or original_file(p)), patch.object(Path, "stat", stat), patch.dict(sys.modules, modules):
        policy = {"proposal_interface": add("interface.json", legacy.interface_descriptor(root)),
                  c.KEY: add("material.json", c.descriptor(root)), "risk_limits": {"max_lookback_bars": 240}}
        renderer = {"path": renderer_path, "sha256": c.sha(source if mode == "forged_hash" else raw)}
        policy["template"] = add("template.json", {"materializer": {"dsl_source": renderer}})
        proof = {"descriptor": {"source_inputs": {"task": add("task.json", {"params": {}}),
                                                  "manifest": add("manifest.json", {})}}}
        if mode == "missing":
            del files[root / renderer_path]
        yield SimpleNamespace(root=root, policy=policy, proof=proof, files=files, renderer=renderer)


class BindingSuccessorTests(unittest.TestCase):
    def assert_entrypoints_stop(self, f, reason):
        with patch.object(c.reopen, "verify_initial_context") as reconstruct, patch.object(c.projection, "build_initial_material_request") as build, patch.object(legacy, "validate_received") as receive:
            with self.assertRaisesRegex(legacy.InterfaceDrift, reason):
                c.build_request(f.root, f.policy, 1, {}, [])
            with self.assertRaisesRegex(legacy.InterfaceDrift, reason):
                c.validate_received(f.root, f.policy, {"context": {}}, {"abstain": True})
            reconstruct.assert_not_called()
            build.assert_not_called()
            receive.assert_not_called()

    def test_delta_is_exactly_the_eight_line_renderer_binding_guard(self):
        raw = old.PATHS["research_material_contract"].read_bytes()
        self.assertEqual(c.sha(raw), EXPECTED_CANDIDATE)
        start = raw.index(b"    # The materializer selects its renderer through the frozen template.")
        tail = b"    reopen.read_reference(root, renderer)\n"
        end = raw.index(tail, start) + len(tail)
        self.assertEqual(raw[start:end].count(b"\n"), 8)
        self.assertEqual(c.sha(raw[:start] + raw[end:]), PREVIOUS_CANDIDATE)

    def test_predecessor_review_and_counterexample_are_preserved(self):
        for name, expected in PREVIOUS_PINS.items():
            self.assertEqual(c.sha((PREVIOUS / name).read_bytes()), expected)

    def test_former_counterexample_now_rejects_different_renderer_hash(self):
        with fixture("mismatched", "alternate-dsl.py") as f:
            with self.assertRaisesRegex(ValueError, "^material_contract:template_renderer_mismatch$"):
                c.verify_binding(f.root, f.policy)

    def test_mismatch_is_an_interface_drift_before_request_or_receive(self):
        with fixture("mismatched", "alternate-dsl.py") as f:
            self.assert_entrypoints_stop(f, "^material_contract:template_renderer_mismatch$")

    def test_matching_renderer_passes_and_actual_selected_log_math_matches(self):
        for path in ("10_scripts/deterministic_hypothesis_dsl.py", "same-bytes-different-path.py"):
            with self.subTest(path=path), fixture(renderer_path=path) as f:
                c.verify_binding(f.root, f.policy)
                with patch.object(c.reopen, "verify_initial_context", return_value=f.proof):
                    actual, _, _, _ = legacy.validator_inputs(f.root, f.policy, {})
                self.assertEqual(ast.dump(old.transform_ast(actual)), ast.dump(old.transform_ast()))
                self.assertEqual(ast.unparse(old.branch("log", module=actual)[0]),
                                 "return np.log(series.clip(lower=float(transform.get('floor', 1e-12))))")

    def test_matching_claimed_hash_but_changed_bytes_is_rejected(self):
        with fixture("forged_hash", "alternate-dsl.py") as f:
            with self.assertRaisesRegex(ValueError, "^material_reopen:reference_hash$"):
                c.verify_binding(f.root, f.policy)
            self.assert_entrypoints_stop(f, "^material_reopen:reference_hash$")

    def test_matching_claimed_hash_but_missing_source_is_rejected(self):
        with fixture("missing", "absent-dsl.py") as f:
            with self.assertRaisesRegex(ValueError, "^material_reopen:reference_file$"):
                c.verify_binding(f.root, f.policy)
            self.assert_entrypoints_stop(f, "^material_reopen:reference_file$")

    def test_template_reference_bytes_are_rechecked(self):
        with fixture() as f:
            f.files[f.root / f.policy["template"]["path"]] += b"\n"
            self.assert_entrypoints_stop(f, "^material_reopen:reference_hash$")

    def test_missing_template_is_an_engineering_fault(self):
        with fixture() as f:
            del f.policy["template"]
            self.assert_entrypoints_stop(f, "template")

    def test_renderer_path_cannot_escape_package(self):
        with fixture() as f:
            value = {"materializer": {"dsl_source": {**f.renderer, "path": "../outside.py"}}}
            f.files[f.root / "template.json"] = c.encoded(value)
            f.policy["template"]["sha256"] = c.sha(f.files[f.root / "template.json"])
            self.assert_entrypoints_stop(f, "^material_reopen:reference_path$")


if __name__ == "__main__":
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BindingSuccessorTests))
    unchanged = old.BASELINE == {name: c.sha(path.read_bytes()) for name, path in old.PATHS.items()}
    preserved = all(c.sha((PREVIOUS / name).read_bytes()) == value for name, value in PREVIOUS_PINS.items())
    evidence = {"mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "scope": "P1_EIGHT_LINE_RENDERER_BINDING_DELTA_ONLY",
                "candidate_sha256": old.BASELINE["research_material_contract"], "predecessor_candidate_sha256": PREVIOUS_CANDIDATE,
                "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
                "skipped": len(result.skipped), "forbidden_attempts": old.ATTEMPTS,
                "source_pins": old.BASELINE, "reviewed_sources_unchanged": unchanged,
                "predecessor_artifact_pins": PREVIOUS_PINS, "predecessor_artifacts_preserved": preserved,
                "real_source_shadow_new_hash": "NOT_RUN_PENDING_MAIN", "native_pandas_freqtrade_execution": "NOT_RUN",
                "not_acceptance": True, "test_output": output.getvalue()}
    print(json.dumps(evidence, sort_keys=True, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and unchanged and preserved and not any(old.ATTEMPTS.values()) else 1)
