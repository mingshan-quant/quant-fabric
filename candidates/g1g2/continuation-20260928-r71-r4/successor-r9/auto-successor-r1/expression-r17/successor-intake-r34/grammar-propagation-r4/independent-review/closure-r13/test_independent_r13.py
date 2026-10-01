"""Bounded local tests and explicit code slices. No actor/HMAC success mocks.

Filesystem fixtures are NOT genuine qualification or signing evidence. The
consumption slice deliberately excludes the preceding authority gate and tests
only what the terminal checks after that gate.
"""
import ast
import copy
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE / "closure-r13"))
import scoped_review_r13 as Q
import consume_review_r13 as C

spec = importlib.util.spec_from_file_location("independent_terminal_r13", BASE / "receiver-terminal-r13/retire_epoch_r13.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)


class LocalReader:
    encoded = staticmethod(R.encode)
    decode = staticmethod(R.decode)
    raw = staticmethod(R.read)
    reference = staticmethod(lambda root, path: R.ref(root, Path(path).relative_to(root)))
    physical = staticmethod(R.physical)

    @staticmethod
    def checked(root, reference):
        raw = R.read(R.physical(root, reference["path"]))
        R.require(R.digest(raw) == reference["sha256"], "unit_fixture_hash")
        return raw

    @staticmethod
    def freeze(path, value):
        R.append_exact(path, value if isinstance(value, bytes) else R.encode(value))


def function_tree(path, name):
    return next(node for node in ast.parse(path.read_bytes()).body
                if isinstance(node, ast.FunctionDef) and node.name == name)


class OwnedFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="case-", dir=HERE)
        self.root = Path(self.temp.name).resolve()

    def tearDown(self):
        self.temp.cleanup()

    def put(self, path, body):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body if isinstance(body, bytes) else R.encode(body))
        return path

    def snapshot(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}


class OriginalActorEvidence(unittest.TestCase):
    def test_final_assembler_pins_new_test_dependencies_and_labels_builder_proof(self):
        path = BASE / "closure-r13/assemble_terminal_review.py"
        main = function_tree(path, "main")
        initial_paths = next(node.value for node in main.body if isinstance(node, ast.Assign)
                             and any(isinstance(target, ast.Name) and target.id == "paths" for target in node.targets))
        q_paths = types.SimpleNamespace(HERE=BASE / "closure-r13", OLD=BASE / "closure-r12",
            RESOURCE=Path("unit-resource"), UPPER=Path("unit-upper"), PRIOR_RESOURCE=Path("unit-prior"))
        terminal = BASE / "receiver-terminal-r13/retire_epoch_r13.py"
        values = eval(compile(ast.Expression(body=initial_paths), str(path), "eval"), {},
            dict(Path=Path, __file__=str(path), Q=q_paths, source_path=Path("unit-source"),
                 proof_path=Path("unit-proof"), terminal=terminal,
                 request=BASE / "closure-r13/qualification-request.txt"))
        for required in (terminal.with_name("test_lifecycle_reuse.py"), terminal.with_name("tests-first-failure.txt"),
                         BASE / "receiver-terminal-r12/test_retire_epoch_r12.py",
                         BASE / "closure-r13/test_consumer_record.py", BASE / "closure-r13/raw-tests.txt"):
            self.assertIn(required, values)
            self.assertTrue(required.is_file())
        self.assertIn("BUILDER_READ_ONLY_NOT_ACTOR_SIGNATURE", path.read_text())
        proof = R.decode((BASE / "closure-r12/H64-predicate-adjudication.builder.json").read_bytes())
        self.assertTrue(proof["builder_only"])
        self.assertFalse(proof["independent_acceptance"])
        self.assertFalse(proof["signature"])
        # Main's five boolean results are NOT used as our acceptance evidence.

    def test_actual_H64_raw_complete_rejected_not_laundered(self):
        old = BASE / "closure-r12"
        intent_raw = (old / "H64-intent.actual.json").read_bytes()
        invocation_raw = (old / "H64-invocation.actual.json").read_bytes()
        self.assertEqual(R.digest(intent_raw), Q.H64_INTENT_COPY_SHA)
        self.assertEqual(R.digest(invocation_raw), Q.H64_INVOCATION_COPY_SHA)
        debit, invocation = R.decode(intent_raw), R.decode(invocation_raw)
        capture = R.decode((old / "H64-capture-proof.actual.json").read_bytes())
        outcome = R.decode((old / "H64-native-outcome.actual.json").read_bytes())
        self.assertEqual(debit["authorization_ref"], "manifest-sha256:" + Q.OLD_MANIFEST_SHA)
        self.assertEqual(capture["binding"]["authorization_ref"], debit["authorization_ref"])
        self.assertFalse(capture["native_success"])
        self.assertEqual(capture["execution"], dict(error=None, native_exit_code=1,
            origin="observed_process", raw_complete=True, reason="exited", wrapper_signal=None))
        self.assertEqual(capture["query_sha256"], invocation["request_sha256"])
        self.assertEqual(outcome["receipt"], capture["files"]["receipt"])
        self.assertEqual(outcome["status"], "NATIVE_FAILURE_PRESERVED")
        self.assertIn("NOT_ACCEPTED_FOR_SIGNATURE", outcome["independent_text"])
        self.assertFalse(outcome["signature_checked"])
        self.assertFalse(outcome["registration"])
        self.assertFalse(outcome["automatic_retry"])

    def test_L3_actual_authorization_exists_wrong_actor_template_literal(self):
        old = BASE / "closure-r12"
        source = (old / "verifier.original.H64.py").read_bytes()
        self.assertEqual(R.digest(source), "2747bb80637b14ade46d2731f25e7e26db66121998dd11640be0549bebadd73a")
        invocation = R.decode((old / "H64-invocation.actual.json").read_bytes())
        debit = R.decode((old / "H64-intent.actual.json").read_bytes())
        args = invocation["args"]
        self.assertEqual(args.count("--authorization-ref"), 1)
        self.assertEqual(args[args.index("--authorization-ref") + 1], debit["authorization_ref"])
        self.assertIn(debit["authorization_ref"], args)
        self.assertEqual(R.digest((old / "qualification-request.txt").read_bytes()), invocation["request_sha256"])
        calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "rec"]
        l3 = next(node for node in calls if node.args and isinstance(node.args[0], ast.Constant)
                  and node.args[0].value == "L3.request_and_authorization_binding")
        literal = next(node for node in ast.walk(l3.args[1]) if isinstance(node, ast.Dict))
        expected = ast.literal_eval(literal)
        self.assertEqual(expected["sha256"], invocation["template"]["sha256"])
        self.assertNotEqual(expected["path"], invocation["template"]["path"])
        self.assertIn("expression-r17/successor-intake-r34/choices-compat-r16", expected["path"])
        self.assertTrue(invocation["template"]["path"].endswith("auto-successor-r1/choices-compat-r16/native-invocation.json"))
        self.assertEqual(invocation["template"]["sha256"], "03901e00e609b00988723fb5c9898c8833f118b35ce9bdb6ace085e482c566cc")

    def test_remaining_actor_predicate_errors_are_independently_derived(self):
        old = BASE / "closure-r12"
        actor = (old / "verifier.original.H64.py").read_text()
        self.assertIn("target_path=str(REVIEW / p / 'manifest.json')", actor)
        self.assertIn("inventory[qual_path] == {'path': qual_path, 'sha256': sha(phys(qual_path))}", actor)
        debit = R.decode((old / "H64-intent.actual.json").read_bytes())
        ref = {"path": str(Q.OLD_H64.relative_to(Q.ROOT)), "sha256": Q.H64_INTENT_COPY_SHA}
        self.assertNotEqual(debit, ref)
        self.assertIn("target_path=str((HERE/phase/'manifest.json').relative_to(ROOT))", (old / "scoped_review_r12.py").read_text())
        relay = BASE / "future-receiver-r7/candidate/research_settlement_relay_r37.py"
        relay_raw = relay.read_bytes()
        self.assertEqual(R.digest(relay_raw), "db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97eea22")
        self.assertIn("db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97bEEA22", actor)
        function = function_tree(relay, "legacy_reconcile")
        disabled = next(node for node in function.body if isinstance(node, ast.If)
                        and "DISABLED" in ast.unparse(node))
        self.assertTrue(any(isinstance(node, ast.Return) for node in disabled.body))
        following = [node for node in function.body if node.lineno > disabled.end_lineno]
        self.assertTrue(following)
        # AST control flow only; this is NOT a real relay or whole actor replay.


class PreintentAndBounds(OwnedFixture):
    def test_qualification_only_exact_caps_upper_and_distinct_target(self):
        self.assertEqual(Q.PHASES, ("qualification",))
        self.assertEqual(Q.LIMITS, R.REVIEW_LIMITS)
        self.assertEqual(Q.LIMITS, dict(historical_debits=64, additional_calls=1, global_total=65,
            parallel=1, paid_retries=0, max_turns=24, run_seconds=240, timeout=270))
        self.assertEqual(Q.UPPER_SHA, "a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e")
        for fn in (Q.purpose, Q.intent, Q.validate, Q.run):
            with self.assertRaisesRegex(ValueError, "qualification_only"):
                fn("runtime")
        self.assertNotEqual(Q.intent("qualification"), Q.OLD_H64)
        self.assertNotEqual(Q.intent("qualification"), Q.OLD_H65)

    def test_preintent_partial_resume_exact_bytes_no_debit(self):
        hub = self.root
        local = hub / R.REVIEW
        local.mkdir(parents=True)
        control = hub / "09_configs/research_settlement_receiver_state/scoped-reviews-closure-r13"
        control.mkdir(parents=True, mode=0o700)
        invocation = {"args": ["unit-fixture-only"], "automatic_from_settlement": False}
        request = b"unit-fixture qualification\n"
        with patch.multiple(Q, ROOT=hub, HERE=local, CONTROL=control):
            folder = local / "native/qualification"
            for prefix in (0, 1, 2):
                Q.resume_preintent(LocalReader, "qualification", folder, request, invocation)
                self.assertFalse(Q.intent("qualification").exists())
                self.assertEqual((folder / "request.txt").read_bytes(), request)
                before = self.snapshot()
                Q.resume_preintent(LocalReader, "qualification", folder, request, invocation)
                self.assertEqual(before, self.snapshot())
                if prefix < 2:
                    (folder / "invocation.json").unlink()
                    if prefix == 0:
                        (Q.intent("qualification").parent / "invocation.json").unlink()
            before = self.snapshot()
            with self.assertRaisesRegex(ValueError, "preintent_existing_bytes"):
                Q.resume_preintent(LocalReader, "qualification", folder, b"changed\n", invocation)
            self.assertEqual(before, self.snapshot())
            (folder / "foreign.json").write_bytes(b"foreign")
            before = self.snapshot()
            with self.assertRaisesRegex(ValueError, "preintent_owned_directory_only"):
                Q.resume_preintent(LocalReader, "qualification", folder, request, invocation)
            self.assertEqual(before, self.snapshot())

    def test_inventory_64_to_65_bookkeeping_and_extra_rejections(self):
        # Only inventory bookkeeping is isolated; historical_64 authority is NOT proved here.
        old = self.root / "old.json"
        old.write_bytes(R.encode({"unit": "unit-history"}))
        refs = [{"path": f"unit-history/{i}", "sha256": "0" * 64} for i in range(64)]
        history = {row["path"]: {"unit": "unit-history"} for row in refs}
        value = {"historical_intents": refs, "recovery_contract": {"unit_fixture": True}}
        local = self.root / R.REVIEW
        manifest = self.put(R.REVIEW / "qualification/manifest.json", {"scope": "unit-fixture-only"})
        control = self.root / "09_configs/research_settlement_receiver_state/scoped-reviews-closure-r13"
        resource = self.put("resource.json", {"unit_fixture": True})
        seen = []

        def only_history(g, prior, retained):
            seen.append(set(retained))
            self.assertEqual(retained, history)
            return refs, value["recovery_contract"]

        with patch.multiple(Q, ROOT=self.root, HERE=local, CONTROL=control, RESOURCE=resource), patch.object(Q, "historical_64", only_history):
            Q.validate_inventory(LocalReader, {}, value, history)
            path = Q.intent("qualification")
            current = dict(at=datetime.now(timezone.utc).isoformat(),
                unit="qf-native-closure-r13-corrective-qualification",
                authorization_ref="manifest-sha256:" + R.digest(manifest.read_bytes()),
                status="ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY",
                resource_revision=LocalReader.reference(self.root, resource))
            self.put(path.relative_to(self.root), current)
            inventory = dict(history, **{str(path.relative_to(self.root)): current})
            Q.validate_inventory(LocalReader, {}, value, inventory)
            for extra in ("h66/launch-intent.json", "old-runtime/launch-intent.json"):
                with self.assertRaisesRegex(ValueError, "bounded_inventory"):
                    Q.validate_inventory(LocalReader, {}, value, dict(inventory, **{extra: {}}))
            changed = dict(current, authorization_ref="manifest-sha256:wrong-target")
            self.put(path.relative_to(self.root), changed)
            with self.assertRaisesRegex(ValueError, "new_intent_exact_phase_and_resource"):
                Q.validate_inventory(LocalReader, {}, value, dict(history, **{str(path.relative_to(self.root)): changed}))
            self.assertTrue(all(paths == set(history) for paths in seen))


class TerminalWrites(OwnedFixture):
    def setUp(self):
        super().setUp()
        (self.root / R.OWNED).mkdir(parents=True)
        self.before = R.encode({"enabled": True, "max_events": 4, "unit_fixture_only": True})
        self.after = R.encode({"enabled": False, "max_events": 4, "unit_fixture_only": True})
        self.put(R.ACTIVE, self.before)
        self.put(R.CONTROL / "config.json", self.before)
        self.put(R.LIVE, (BASE / "closure-r12/preimage/09_configs/research_programs_v1.json").read_bytes())
        self.put(R.UNKNOWN["path"], b"unit original unknown preserved\n")
        self.reg = R.encode({"status": "REGISTERED_READ_BACK_NOT_ACCEPTANCE", "unit_fixture_only": True})
        self.completion = R.encode({"status": "REGISTERED_AWAITING_ORIGINAL_OBSERVER", "unit_fixture_only": True})
        self.plan = {"unit_fixture_only": True, "original_H63_signature": {"path": "NOT_AN_AUTHORITY_FIXTURE", "sha256": "0" * 64},
                     "registration_result_sha256": R.digest(self.reg), "completion_sha256": R.digest(self.completion)}

    def write(self, failure=None):
        return R.phase_write(self.root, self.plan, self.before, self.after, self.reg, self.completion, failure_after=failure)

    def test_interrupt_after_intent_registration_completion_config_then_replay(self):
        for phase in ("intent", "registration", "completion", "config"):
            with self.subTest(phase=phase):
                with self.assertRaises(RuntimeError):
                    self.write(phase)
                self.assertEqual((self.root / R.UNKNOWN["path"]).read_bytes(), b"unit original unknown preserved\n")
        self.write()
        before = self.snapshot()
        self.write()
        self.assertEqual(before, self.snapshot())
        self.assertEqual((self.root / R.ACTIVE).read_bytes(), self.after)

    def test_foreign_retirement_or_rollback_receipt_no_write(self):
        for name in ("retirement-receipt.json", "rollback-receipt.json"):
            path = self.put(R.OWNED / name, b"foreign receipt")
            before = self.snapshot()
            with self.assertRaises(ValueError):
                self.write()
            self.assertEqual(before, self.snapshot())
            path.unlink()

    def test_rollback_preserves_receipts_not_healthy_not_rearmed(self):
        self.write()
        receipt = (self.root / R.OWNED / "retirement-receipt.json").read_bytes()
        completion = (self.root / R.CONTROL / "completion.json").read_bytes()
        result = R.restore_config_only(self.root, self.plan, self.before, self.after)
        self.assertFalse(result["receiver_operational"])
        self.assertFalse(result["database_restored"])
        self.assertEqual((self.root / R.ACTIVE).read_bytes(), self.before)
        self.assertEqual((self.root / R.OWNED / "retirement-receipt.json").read_bytes(), receipt)
        self.assertEqual((self.root / R.CONTROL / "completion.json").read_bytes(), completion)
        before = self.snapshot()
        self.assertEqual(R.restore_config_only(self.root, self.plan, self.before, self.after), result)
        self.assertEqual(before, self.snapshot())
        with self.assertRaisesRegex(ValueError, "rolled_back_epoch_not_rearmed"):
            self.write()
        self.assertEqual(before, self.snapshot())

    def test_five_locks_contention_releases_prior_acquisitions(self):
        self.assertEqual(len(R.LOCKS), 5)
        locks = [self.put(f"lock-{i}", b"") for i in range(5)]
        with locks[3].open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError), R.fences(locks):
                self.fail("must not enter with a conflicting fourth fence")
            for lock in locks[:3]:
                with lock.open("rb") as check:
                    fcntl.flock(check, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with R.fences(locks):
            pass

    def test_countercase_replay_foreign_completion_appends_registration_before_reject(self):
        with self.assertRaises(RuntimeError):
            self.write("intent")
        self.put(R.CONTROL / "completion.json", b"foreign completion")
        self.assertFalse((self.root / R.CONTROL / "registration-result.json").exists())
        with self.assertRaisesRegex(ValueError, "append_conflict:completion.json"):
            self.write()
        self.assertTrue((self.root / R.CONTROL / "registration-result.json").exists())
        self.assertEqual((self.root / R.ACTIVE).read_bytes(), self.before)


class ConsumptionSlices(OwnedFixture):
    def test_countercase_three_field_consumption_gate_ignores_actor_and_capture(self):
        fn = function_tree(Path(R.__file__), "exact_scope")
        start = next(i for i, node in enumerate(fn.body) if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == "consumption_path" for target in node.targets))
        gate = ast.FunctionDef(name="post_authority_consumption_gate",
            args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=name) for name in ("root", "manifest", "review", "event_id")],
                               kwonlyargs=[], kw_defaults=[], defaults=[]),
            body=copy.deepcopy(fn.body[start:-1]) + [ast.Return(value=ast.Name(id="consumption", ctx=ast.Load()))],
            decorator_list=[])
        namespace = dict(vars(R))
        tree = ast.fix_missing_locations(ast.Module(body=[gate], type_ignores=[]))
        exec(compile(tree, str(R.__file__) + ":post-authority-slice", "exec"), namespace)
        manifest = self.put("unit-manifest.json", {"unit_fixture_only": True})
        review = {"path": "unit-resource.json", "sha256": "0" * 64}
        body = {"manifest": R.ref(self.root, manifest.relative_to(self.root)), "resource": review, "registry_event_id": "unit-event"}
        self.put(R.REVIEW / "native/qualification/consumption.json", body)
        actual = namespace[gate.name](self.root, manifest.relative_to(self.root), review, "unit-event")
        self.assertEqual(actual, body)
        self.assertNotIn("actor_receipt", actual)
        self.assertNotIn("native_capture", actual)
        self.assertNotIn("consumer", actual)
        # NO original authority function, signature producer or Registry was mocked/called.

    def test_current_native_record_gate_rejects_incomplete_and_signal(self):
        complete = dict(reason="exited", raw_complete=True, native_exit_code=0, error=None, wrapper_signal=None)
        self.assertEqual(C.recorded_native({"execution": complete, "native_success": True}, {"text": "unit final text"}),
                         {"native_exit_code": 0, "native_success": True})
        for key, value in (("raw_complete", False), ("error", "incomplete"), ("wrapper_signal", "SIGTERM"), ("native_exit_code", 2)):
            with self.assertRaisesRegex(ValueError, "complete_native_record"):
                C.recorded_native({"execution": dict(complete, **{key: value}), "native_success": True}, {"text": "unit final text"})
        for result in (None, {}, {"text": ""}, {"text": "  "}):
            with self.assertRaises(ValueError):
                C.recorded_native({"execution": complete, "native_success": True}, result)

    def test_fixed_history_refusal_substring_never_grants_current_acceptance(self):
        text = "Current R13 reviewed; original H64 NOT_ACCEPTED_FOR_SIGNATURE is preserved."
        for code in (0, 1):
            proof = dict(native_success=code == 0, execution=dict(reason="exited", raw_complete=True,
                         native_exit_code=code, error=None, wrapper_signal=None))
            self.assertEqual(C.recorded_native(proof, {"text": text}),
                             dict(native_exit_code=code, native_success=code == 0))
        target = {"sha256": "unit-target-not-an-acceptance"}
        debit = {"at": "2026-10-01T17:00:00+00:00"}
        for signed in (None, {}, dict(reviewed_by="Builder", manifest_sha256=target["sha256"], decision="ACCEPTED"),
                       dict(reviewed_by="cloud-hub-01 / Hermes", manifest_sha256="old-H64", decision="ACCEPTED"),
                       dict(reviewed_by="cloud-hub-01 / Hermes", manifest_sha256=target["sha256"], decision="REJECTED")):
            with self.assertRaises(ValueError):
                C.check_current_actor(signed, target, debit)
        main = function_tree(Path(C.__file__), "main")
        calls = [(node.lineno, ast.unparse(node.func)) for node in ast.walk(main) if isinstance(node, ast.Call)]
        authority = next(line for line, name in calls if name == "accepted_reader._accepted")
        predicate = next(line for line, name in calls if name == "check_current_actor")
        first_output = min(line for line, name in calls if name == "guard.freeze")
        self.assertLess(authority, predicate)
        self.assertLess(predicate, first_output)
        # Pure result and negative metadata checks; NO genuine signature success claimed.


if __name__ == "__main__":
    unittest.main(verbosity=2)
