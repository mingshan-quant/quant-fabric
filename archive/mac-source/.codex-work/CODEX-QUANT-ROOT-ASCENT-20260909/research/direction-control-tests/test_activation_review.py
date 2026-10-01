"""Extend Main's unittest cases with bounded gap characterization, not approval."""
import ast
import hashlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
ROOT = RESEARCH.parent
ACTIVATOR = RESEARCH / "activate_direction_control.py"
MAIN_TESTS = RESEARCH / "test_direction_activation.py"
ACTIVATOR_SHA = "5d4aa801468a1d1e763ea1bf3bf881f0fe0b53ae020f428690e700686cdb49ed"
MAIN_TESTS_SHA = "dc39d3e7d895943a8300bdaca81211b2ba36ab4d6181624c580f1f4517ff2529"
INPUTS = ROOT / (
    "storage/initial-balance-audit/prospective-program/builder-v1/activation/"
    "followup-v4/inputs/10_scripts"
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, expected):
    raw = path.read_bytes()
    if sha(raw) != expected:
        raise ValueError("changed_input:" + path.name)
    return raw


def load_original():
    pinned(ACTIVATOR, ACTIVATOR_SHA)
    pinned(MAIN_TESTS, MAIN_TESTS_SHA)
    spec = importlib.util.spec_from_file_location("main_activation_pure_tests", MAIN_TESTS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


original = load_original()
OBSERVED = []


def policy_and_classifier():
    tree = ast.parse((INPUTS / "task_lifecycle_closure_audit.py").read_bytes())
    native = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
              if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
              and n.targets[0].id in {"TERMINAL", "ACTIVE"}}
    tree = ast.parse((INPUTS / "worker_dispatch_gate.py").read_bytes())
    parts = [n for n in tree.body if
             (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
              and n.targets[0].id == "TASK_TYPES_BY_RISK_CLASS") or
             (isinstance(n, ast.FunctionDef) and n.name in {"normalize_task_type", "classify_task_risk"})]
    namespace = {}
    exec(compile(ast.Module(body=parts, type_ignores=[]), "<native-classifier-only>", "exec"), namespace)
    return native, namespace["classify_task_risk"]


def transaction_code():
    tree = ast.parse(pinned(ACTIVATOR, ACTIVATOR_SHA))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    block = next(n for n in ast.walk(main) if isinstance(n, ast.Try) and any(
        isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "install"
        for x in ast.walk(n)))
    return compile(ast.Module(body=[block], type_ignores=[]), "<actual-registration-try-only>", "exec")


def transaction_fixture(directory, fault):
    before, after, foreign = b'{"registry":"before"}\n', b'{"registry":"after"}\n', b'{"registry":"foreign"}\n'
    registry = directory / "registry.json"
    registry.write_bytes(before)
    events = []

    def install(path, raw, info, expected_sha256=None):
        assert path == registry and sha(path.read_bytes()) == expected_sha256
        events.append("install_after" if raw == after else "restore_before")
        path.write_bytes(raw)

    def record(path, value):
        events.append("record_" + path.name)
        path.write_text(json.dumps(value, sort_keys=True))
        if fault == "success_receipt_after_write" and path.name == "receipt.json":
            raise OSError("synthetic_receipt_fsync_failure")

    class Controller:
        @staticmethod
        def validate_registered_task(task, root):
            events.append("post_install_validate")
            if fault == "validation":
                raise ValueError("synthetic_validation_failure")
            if fault == "foreign_write":
                registry.write_bytes(foreign)
                raise ValueError("synthetic_foreign_writer")
            if fault == "sigterm":
                os.kill(os.getpid(), signal.SIGTERM)

    namespace = dict(REG=registry, ROOT=directory, out=directory, before=before, after=after,
                     info={}, REG_SHA=sha(before), sha=sha, install=install, record=record,
                     controller=Controller, task={}, proof={})
    try:
        exec(transaction_code(), namespace)
    except (ValueError, OSError) as error:
        events.append("raised_" + str(error))
    return {"events": events, "registry": registry.read_bytes().decode().strip(),
            "receipt": json.loads((directory / "receipt.json").read_text()) if (directory / "receipt.json").exists() else None,
            "failure": json.loads((directory / "failure.json").read_text()) if (directory / "failure.json").exists() else None}


class IndependentTests(original.Tests):
    def test_characterize_stale_claim_future_or_missing_lease(self):
        native, _ = policy_and_classifier()
        for expiry in ["2099-01-01T00:00:00Z", None, "invalid"]:
            rows = self.rows()
            rows[0].update(status="stale_claim", lease_expires_at=expiry)
            result = original.api["budget"](rows, "new", "new-source", native)
            self.assertEqual(result["attempts_charged"], 4)
        OBSERVED.append({"finding": "stale_claim_lease_not_verified", "future_missing_invalid_lease_accepted": True,
                         "scope": "synthetic histories, not current canonical state"})

    def test_characterize_native_research_type_not_counted(self):
        native, classify = policy_and_classifier()
        types = ["freqtrade_parameter_matrix", "freqtrade_fee_sensitivity", "freqtrade_bias_analysis"]
        for task_type in types:
            self.assertEqual(classify(task_type, {}), "RESEARCH_EXECUTION")
            for status in ["running", "completed"]:
                rows = self.rows()
                rows.append(dict(id="root-ascent-20260909-synthetic-extra", type=task_type, status=status,
                                 claim="synthetic-extra-claim", program=None, semantic="different", strategy_sha="different"))
                result = original.api["budget"](rows, "new", "new-source", native)
                self.assertEqual(result["attempts_charged"], 4)
        OBSERVED.append({"finding": "root_research_type_under_count", "native_research_types_ignored": types,
                         "reported_consumed": 4, "synthetic_distinct_claimed_tasks": 5,
                         "tested_extra_statuses": ["running", "completed"],
                         "scope": "pure budget only; other admission gates not evaluated"})

    def test_transaction_success_no_builder_enqueue(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="activation-review-") as path:
            result = transaction_fixture(Path(path), "none")
        self.assertEqual(result["receipt"]["status"], "REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE")
        self.assertIsNone(result["failure"])
        self.assertEqual(result["events"], ["install_after", "post_install_validate", "record_receipt.json"])

    def test_validation_failure_restores_preimage(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="activation-review-") as path:
            result = transaction_fixture(Path(path), "validation")
        self.assertEqual(result["registry"], '{"registry":"before"}')
        self.assertEqual(result["failure"]["status"], "FAILED_REGISTRY_RESTORED")
        self.assertIsNone(result["receipt"])

    def test_foreign_registry_preserved_on_failure(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="activation-review-") as path:
            result = transaction_fixture(Path(path), "foreign_write")
        self.assertEqual(result["registry"], '{"registry":"foreign"}')
        self.assertEqual(result["failure"]["status"], "FOREIGN_WRITE_PRESERVED")
        self.assertNotIn("restore_before", result["events"])

    def test_characterize_partial_success_receipt_with_rollback(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="activation-review-") as path:
            result = transaction_fixture(Path(path), "success_receipt_after_write")
        self.assertEqual(result["registry"], '{"registry":"before"}')
        self.assertEqual(result["receipt"]["status"], "REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE")
        self.assertEqual(result["failure"]["status"], "FAILED_REGISTRY_RESTORED")
        OBSERVED.append({"finding": "success_and_failure_receipts_can_coexist", **result})

    def test_characterize_default_sigterm_after_install(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="activation-review-") as path:
            directory = Path(path)
            result = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--signal-child", str(directory)],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, -signal.SIGTERM)
            self.assertEqual((directory / "registry.json").read_bytes(), b'{"registry":"after"}\n')
            self.assertFalse((directory / "receipt.json").exists())
            self.assertFalse((directory / "failure.json").exists())
        OBSERVED.append({"finding": "sigterm_leaves_after_without_receipt_or_rollback", "child_returncode": result.returncode,
                         "scope": "actual transaction AST with isolated fake I/O; default process signal behavior"})


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--signal-child":
        directory = Path(sys.argv[2]).resolve()
        assert directory.parent == HERE and directory.name.startswith("activation-review-")
        transaction_fixture(directory, "sigterm")
        raise SystemExit("SIGTERM did not terminate child")
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(IndependentTests))
    pinned(ACTIVATOR, ACTIVATOR_SHA)
    pinned(MAIN_TESTS, MAIN_TESTS_SHA)
    print(json.dumps({"schema": "local_activation_gap_characterization_v1",
                      "observed_at_utc": datetime.now(timezone.utc).isoformat(),
                      "status": "CONFIRMED_GAPS_NOT_ACTIVATION_APPROVAL",
                      "source_sha256": ACTIVATOR_SHA, "main_tests_sha256": MAIN_TESTS_SHA,
                      "review_tests_sha256": sha(Path(__file__).read_bytes()),
                      "tests": result.testsRun, "test_assertions_passed": result.wasSuccessful(),
                      "failures": len(result.failures), "errors": len(result.errors),
                      "production_mutation": False, "network_calls": 0, "formal_acceptance": False,
                      "scope": "10 inherited pure tests plus 7 independent synthetic characterization cases; no full main or real native DB/locks",
                      "observations": OBSERVED, "output": output.getvalue()}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
