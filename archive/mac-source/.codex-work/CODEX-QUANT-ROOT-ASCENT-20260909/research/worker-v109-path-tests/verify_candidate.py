"""Run candidate checks and read-only inherited suites, with owned scratch/output."""
import argparse
import ast
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
CANDIDATE = BASE / "worker-v109"
sys.path[:0] = [str(HERE), str(CANDIDATE)]
import test_paths


def load_retargeted(name, source):
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    tree = ast.parse(source.read_bytes())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ROOT" for t in node.targets):
            node.value = ast.Call(func=ast.Name(id="Path", ctx=ast.Load()),
                                  args=[ast.Constant(str(CANDIDATE))], keywords=[])
    exec(compile(ast.fix_missing_locations(tree), str(source), "exec"), module.__dict__)
    assert module.worker is test_paths.worker
    return module


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("pre-freeze", "frozen", "review"), default="review")
    args = parser.parse_args()
    inherited = load_retargeted("v108_behavior_for109", BASE / "worker-v108/test_v108.py")
    historical_custody = BASE / "independent-cashflow-check/execution-contract-target/hub-custody/sealed108/snapshot/candidate/native_execution_result_custody.py"
    expected_custody = json.loads((BASE / "worker-v108/CAS_RECEIPT.json").read_bytes())["tested_main_custody_caller_sha256"]
    assert sha(historical_custody) == expected_custody
    original_load = inherited.load
    def historical_load(name, path):
        return original_load(name, historical_custody if name == "actual_main_custody108" else path)
    inherited.load = historical_load
    transport = load_retargeted("v104_transport_for109", BASE / "worker-transport/test_transport.py")
    replacements = {
        "test_cashflow_and_worker_nonrecovery_methods_unchanged": "ScopeTests.test_only_research_methods_and_capability_can_change",
        "test_full_106_source_helpers_recovery_ids_and_capabilities_unchanged": "ScopeTests plus frozen runtime/manifest assertions",
        "test_patch_changes_only_target_method_and_does_not_touch_economic_tail": "ScopeTests compares every non-research v108 method including full economic runner",
        "test_unrelated_download_writer_and_decision_ast_unchanged": "ScopeTests compares every non-research v108 method including generic download and decisions",
    }
    prior_tests = [test for test in flatten(inherited.suite()) if test._testMethodName not in replacements]
    transport_tests = [test for test in flatten(unittest.defaultTestLoader.loadTestsFromTestCase(transport.TransportTests))
                       if test._testMethodName != "test_generic_download_and_economic_gate_ast_unchanged"]
    groups = {
        "new_paths_and_scope": unittest.defaultTestLoader.loadTestsFromModule(test_paths),
        "v108_behavior": unittest.TestSuite(prior_tests),
        "transport_regression": unittest.TestSuite(transport_tests),
    }
    original = tempfile.TemporaryDirectory
    def owned(*positional, **kwargs):
        kwargs["dir"] = CANDIDATE
        return original(*positional, **kwargs)
    summary = {}
    combined = io.StringIO()
    with patch.object(tempfile, "TemporaryDirectory", owned):
        for name, suite in groups.items():
            combined.write("GROUP " + name + "\n")
            with redirect_stdout(combined), redirect_stderr(combined):
                result = unittest.TextTestRunner(stream=combined, verbosity=2).run(suite)
            summary[name] = dict(tests=result.testsRun, failures=len(result.failures),
                                 errors=len(result.errors), skipped=len(result.skipped), passed=result.wasSuccessful())
    pins = json.loads((HERE / "BASE_PINS.json").read_bytes())
    unchanged = all(sha(BASE / name) == expected for name, expected in pins.items())
    receipt = dict(phase=args.phase, passed=all(x["passed"] for x in summary.values()) and unchanged,
                   groups=summary, total_tests=sum(x["tests"] for x in summary.values()),
                   baseline_and_inputs_unchanged=unchanged, baseline_files=len(pins),
                   sources={name: sha(CANDIDATE / name) for name in ("local_worker_client.py", "qf_research_artifact_transport.py")},
                   test_sources={name: sha(HERE / name) for name in ("test_paths.py", "verify_candidate.py")},
                   python=sys.version, platform=platform.platform(),
                   v108_release_assertions_replaced=replacements,
                   v104_release_assertion_replaced="ScopeTests.test_only_research_methods_and_capability_can_change",
                   historical_v108_custody_caller_sha256=expected_custody,
                   current_main_custody_acceptance=False,
                   tested_windows_model=True, actual_windows_target_tested=False,
                   loopback_tls_test=True, ssh_used=False, direct_local01=False,
                   engine_started=False, economic_outcome=False, published=False,
                   independent_acceptance=False)
    output_path = HERE / (args.phase + "-TEST_OUTPUT.txt")
    output_path.write_text(combined.getvalue(), encoding="utf-8")
    receipt["test_output_sha256"] = sha(output_path)
    (HERE / (args.phase + "-verification.json")).write_text(json.dumps(receipt, indent=2) + "\n")
    print(combined.getvalue())
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
