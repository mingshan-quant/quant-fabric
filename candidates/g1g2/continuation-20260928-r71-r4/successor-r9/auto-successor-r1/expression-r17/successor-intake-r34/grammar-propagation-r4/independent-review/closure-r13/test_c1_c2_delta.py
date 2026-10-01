"""Affected-scope tests. No original Root/HMAC authority success is mocked.

The full verification CLI is exercised only on a negative namespace case.
Positive readback and returned-chain expressions are explicit post-authority
code slices, never evidence that real Root/actor/Registry gates passed.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("prior_r13_review", HERE / "test_independent_r13.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R, C, Q, BASE = P.R, P.C, P.Q, P.BASE


def verify_branch():
    main = P.function_tree(Path(C.__file__), "main")
    return next(node for node in main.body if isinstance(node, ast.If)
                and isinstance(node.test, ast.Name) and node.test.id == "verify_only")


class CurrentTerminal(P.TerminalWrites):
    test_countercase_replay_foreign_completion_appends_registration_before_reject = None

    def test_C2_foreign_completion_and_registration_reject_before_any_append(self):
        with self.assertRaises(RuntimeError):
            self.write("intent")
        for name in ("completion.json", "registration-result.json"):
            path = self.put(R.CONTROL / name, b"foreign phase output")
            before = self.snapshot()
            with self.assertRaisesRegex(ValueError, "append_conflict:" + name):
                self.write()
            self.assertEqual(before, self.snapshot())
            path.unlink()


class CurrentRecords(P.ConsumptionSlices):
    test_countercase_three_field_consumption_gate_ignores_actor_and_capture = None


class ChainDelta(P.OwnedFixture):
    def test_C1_actual_verify_only_CLI_rejects_without_real_Root_no_writes(self):
        consumer = R.REVIEW / "consume_review_r13.py"
        self.put(consumer, Path(C.__file__).read_bytes())
        self.put(R.REVIEW / "scoped_review_r13.py", Path(Q.__file__).read_bytes())
        self.put(R.REVIEW / "native/qualification/consumption.json", {
            "manifest": {"path": "unit", "sha256": "0" * 64},
            "resource": {"path": "unit", "sha256": "0" * 64},
            "registry_event_id": "unit-not-an-acceptance"})
        manifest = {"files": [dict(**R.ref(self.root, consumer), bytes=(self.root / consumer).stat().st_size)]}
        before = self.snapshot()
        # Actual child imports actual driver; helpers rejects non-Hub HERE.
        with self.assertRaisesRegex(ValueError, "complete_native_actor_consumption_unverified"):
            R.verified_consumption_chain(self.root, manifest)
        self.assertEqual(before, self.snapshot())

    def test_C1_post_authority_readback_rejects_three_field_or_changed_bytes(self):
        branch = verify_branch()
        check = branch.body[0]
        self.assertIsInstance(check, ast.Expr)
        body = ast.fix_missing_locations(ast.Module(body=[copy.deepcopy(check)], type_ignores=[]))
        event = b'{"unit_fixture":true}\n'
        actor = {"unit_fixture_only": True}
        receipt = {"manifest": {"unit_fixture": True}, "resource": {"unit_fixture": True},
                   "registry_event_id": "unit", "actor_receipt": {"unit_fixture": True},
                   "native_capture": {"unit_fixture": True}, "consumer": {"unit_fixture": True}}
        event_path = self.put("unit-event.json", event)
        actor_path = self.put("unit-actor.json", actor)
        consumption = self.put("unit-consumption.json", receipt)
        namespace = dict(Q=types.SimpleNamespace(ROOT=self.root, require=Q.require), guard=P.LocalReader,
                         event_ref=P.LocalReader.reference(self.root, event_path), event_raw=event,
                         actor_ref=P.LocalReader.reference(self.root, actor_path), actor=actor,
                         consumption=consumption, receipt=receipt)
        execute = lambda: exec(compile(body, str(C.__file__) + ":readback-only-slice", "exec"), namespace)
        before = self.snapshot()
        execute()
        self.assertEqual(before, self.snapshot())
        for bad in ({key: receipt[key] for key in ("manifest", "resource", "registry_event_id")},
                    dict(receipt, consumer={"wrong": True})):
            consumption.write_bytes(R.encode(bad))
            before = self.snapshot()
            with self.assertRaisesRegex(ValueError, "complete_consumption_chain_readback"):
                execute()
            self.assertEqual(before, self.snapshot())
        self.assertFalse(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                             and node.func.attr in {"freeze", "mkdir", "write_bytes", "open"}
                             for statement in branch.body for node in ast.walk(statement)))

    def test_stream_hash_bounded_and_scoped_above_two_MiB(self):
        relative = R.REVIEW / "native/qualification/capture/unit/stdout.raw"
        path = self.put(relative, b"a" * (2097152 + 128))
        self.assertEqual(R.chain_reference(self.root, relative)["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        path.write_bytes(b"a" * (8388608 + 1))
        with self.assertRaisesRegex(ValueError, "native_stream_bound"):
            R.chain_reference(self.root, relative)
        self.put("foreign/stdout.raw", b"x")
        with self.assertRaisesRegex(ValueError, "native_stream_scope"):
            R.chain_reference(self.root, "foreign/stdout.raw")

    def test_countercase_stream_path_swap_not_detected_by_fd_only_stability(self):
        relative = R.REVIEW / "native/qualification/capture/unit/stdout.raw"
        path = self.put(relative, b"a" * 262144)
        old_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        replacement = self.put(relative.with_name("replacement.raw"), b"b" * 262144)
        original_open = Path.open
        swapped = False

        class SwapDuringRead:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return self.stream.__exit__(*args)

            def fileno(self):
                return self.stream.fileno()

            def read(self, size):
                nonlocal swapped
                data = self.stream.read(size)
                if not swapped:
                    replacement.replace(path)
                    swapped = True
                return data

        def intercepted_open(current, *args, **kwargs):
            stream = original_open(current, *args, **kwargs)
            return SwapDuringRead(stream) if current == path else stream

        with patch.object(Path, "open", intercepted_open):
            result = R.chain_reference(self.root, relative)
        self.assertTrue(swapped)
        self.assertEqual(result["sha256"], old_sha)
        self.assertNotEqual(result["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        # Local deterministic file race; no authority or original gate mocked.

    def test_countercase_control_invocation_missing_from_returned_fenced_chain(self):
        branch = verify_branch()
        value = next(node.value for node in branch.body if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == "chain" for target in node.targets))
        local = self.root / R.REVIEW
        folder = local / "native/qualification"
        intent_path = self.put("unit-control/native-attempts/acceptor/launch-intent.json", {"unit_fixture": True})
        control_invocation = self.put(intent_path.parent.relative_to(self.root) / "invocation.json", {"unit_fixture": True})
        for relative in ("unit-manifest.json", "unit-signature.json", "unit-resource.json", "unit-request.txt",
                         R.REVIEW / "consume_review_r13.py", R.REVIEW / "scoped_review_r13.py",
                         R.REVIEW / "native/qualification/invocation.json",
                         R.REVIEW / "native/qualification/capture-proof.json",
                         R.REVIEW / "native/qualification/consumption.json", "unit-event.json", "unit-actor.json"):
            self.put(relative, {"unit_fixture": True})
        refs = lambda relative: R.ref(self.root, relative)
        env = dict(target=refs("unit-manifest.json"), signature=refs("unit-signature.json"),
            debit={"resource_revision": refs("unit-resource.json")}, request_ref=refs("unit-request.txt"),
            guard=P.LocalReader, Q=types.SimpleNamespace(ROOT=self.root, HERE=local, intent=lambda phase: intent_path),
            Path=Path, __file__=str(local / "consume_review_r13.py"), phase="qualification", folder=folder,
            consumption=folder / "consumption.json", event_ref=refs("unit-event.json"), actor_ref=refs("unit-actor.json"),
            snapshots=[], proof={"files": {}})
        returned = eval(compile(ast.Expression(body=value), str(C.__file__) + ":returned-chain-slice", "eval"), {}, env)
        self.assertNotIn(str(control_invocation.relative_to(self.root)), {reference["path"] for reference in returned})
        control_invocation.write_bytes(b"changed control invocation\n")
        self.assertTrue(all(R.chain_reference(self.root, reference["path"]) == reference for reference in returned))
        # Only exact returned-chain expression evaluated. No genuine Root pass claimed.


def load_tests(loader, suite, pattern):
    result = unittest.TestSuite()
    result.addTests(loader.loadTestsFromTestCase(ChainDelta))
    result.addTest(CurrentTerminal(
        "test_C2_foreign_completion_and_registration_reject_before_any_append"))
    return result


if __name__ == "__main__":
    unittest.main(verbosity=2)
