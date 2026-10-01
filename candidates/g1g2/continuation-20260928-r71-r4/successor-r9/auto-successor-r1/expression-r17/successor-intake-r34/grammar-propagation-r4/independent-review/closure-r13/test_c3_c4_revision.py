"""Current C3/C4 and exact revision slices; never genuine authority fixtures."""
import ast
import copy
from datetime import datetime, timezone, timedelta
import importlib.util
from pathlib import Path
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("delta_scaffold", HERE/"test_c1_c2_delta.py")
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
P, R, C, Q = D.P, D.R, D.C, D.Q


def code(nodes, label):
    tree = ast.fix_missing_locations(ast.Module(body=copy.deepcopy(nodes), type_ignores=[]))
    return compile(tree, str(Q.__file__)+":"+label, "exec")


class Fixes(P.OwnedFixture):
    def test_C3_atomic_path_swap_now_rejects(self):
        relative = R.REVIEW/"native/qualification/capture/unit/stdout.raw"
        path = self.put(relative, b"a"*262144)
        replacement = self.put(relative.with_name("replacement.raw"), b"b"*262144)
        opened, swapped = Path.open, []
        class RacingStream:
            def __init__(self, stream): self.stream = stream
            def __enter__(self): return self
            def __exit__(self, *args): return self.stream.__exit__(*args)
            def fileno(self): return self.stream.fileno()
            def read(self, size):
                result = self.stream.read(size)
                if not swapped:
                    replacement.replace(path)
                    swapped.append(True)
                return result
        def intercept(current, *args, **kwargs):
            stream = opened(current, *args, **kwargs)
            return RacingStream(stream) if current == path else stream
        with patch.object(Path, "open", intercept):
            with self.assertRaisesRegex(ValueError, "native_stream_changed"):
                R.chain_reference(self.root, relative)
        self.assertTrue(swapped)

    def test_C4_exact_chain_detects_changed_control_invocation(self):
        # Reuse only the explicit local-fixture setup of the preserved method.
        method = next(
            n for n in ast.walk(ast.parse(Path(D.__file__).read_bytes()))
            if isinstance(n, ast.FunctionDef) and n.name ==
            "test_countercase_control_invocation_missing_from_returned_fenced_chain")
        nodes = copy.deepcopy(method.body)
        # Change the two defect assertions to the current expected behavior.
        changed = 0
        for n in ast.walk(ast.Module(body=nodes, type_ignores=[])):
            if isinstance(n, ast.Attribute) and n.attr in ("assertNotIn", "assertTrue"):
                n.attr = {"assertNotIn": "assertIn", "assertTrue": "assertFalse"}[n.attr]
                changed += 1
        self.assertEqual(changed, 2)
        env = dict(D.__dict__, self=self)
        exec(code(nodes, "EXACT_RETURNED_CHAIN_LOCAL_FIXTURE_ONLY"), env)
        recheck = P.function_tree(Path(R.__file__), "recheck")
        loop = next(n for n in recheck.body if isinstance(n, ast.For)
            and "consumption_chain" in ast.unparse(n.iter))
        with self.assertRaisesRegex(ValueError, "fenced_consumption_chain_changed"):
            exec(code([loop], "EXACT_FENCED_CHAIN_LOOP_ONLY"), dict(
                qualification={"consumption_chain": env["returned"]}, root=self.root,
                require=R.require, chain_reference=R.chain_reference))

    def test_new_freeze_keeps_initial_manifest_and_rejects_rewrite(self):
        source = Path(Q.__file__).parent/"assemble_terminal_review.py"
        spec = importlib.util.spec_from_file_location("local_revision_assembler", source)
        assembler = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(assembler)
        old = self.put(R.REVIEW/"qualification/manifest.json", b"original immutable manifest\n")
        before = old.read_bytes()
        new = self.root/R.REVIEW/"qualification-r2/manifest.json"
        value = {"unit_fixture_only": True, "scope": "EXACT_POST_REGISTRATION_TERMINAL_ONLY"}
        assembler.freeze(new, value)
        assembler.freeze(new, value)
        self.assertEqual(old.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "owned_freeze_conflict"):
            assembler.freeze(new, {"changed": True})
        self.assertEqual(old.read_bytes(), before)

    def test_revision_paths_caps_and_preserved_snapshots(self):
        self.assertEqual(Q.PREPARED_V1_SHA,
            "3b05a552e456b7c87485acfeafa379261537908da0d8c8751d6cfacf26e74f98")
        self.assertEqual(Q.RESOURCE.name, "resource-v2.json")
        self.assertEqual(Q.PREPARED_V1.name, "resource-v1.json")
        self.assertEqual(Q.PHASES, ("qualification",))
        self.assertEqual(Q.LIMITS, R.REVIEW_LIMITS)
        self.assertEqual(Q.LIMITS, dict(historical_debits=64, additional_calls=1,
            global_total=65, parallel=1, paid_retries=0, max_turns=24,
            run_seconds=240, timeout=270))
        with patch.multiple(Q, ROOT=self.root, HERE=self.root/R.REVIEW):
            self.assertEqual(Q.purpose("qualification")["target_path"],
                str(R.REVIEW/"qualification-r2/manifest.json"))
        self.assertEqual(R.REVIEW_RESOURCE.name, Q.RESOURCE.name)
        self.assertIn("qualification-r2/manifest.json", Path(R.__file__).read_text())
        self.assertIn("target_path = Q.ROOT / Q.purpose(phase)['target_path']", Path(C.__file__).read_text())
        pins = {
            "scoped_review_r13.py": "0d44036e054b677707765160d82cab6e53b5cc072c39c6ff736c6485c77d8510",
            "consume_review_r13.py": "70e4f1a63ee15d38f3fafc39834d314e0c8338e4de25d88c57176831a4b1afdb",
            "retire_epoch_r13.py": "57c874093b00f13663e085b6c3719d46c21e445da11077455d9c30e70d986703",
            "assemble_terminal_review.py": "24c5b462e71b15b55b35555dd44b241440897cb67cba6e1570cf47ede59790e0"}
        for name, sha in pins.items():
            self.assertEqual(R.digest((Path(Q.__file__).parent/"pre-c3-c4-freeze"/name).read_bytes()), sha)
        assembler = (Path(Q.__file__).parent/"assemble_terminal_review.py").read_text()
        self.assertIn("paths += [Q.PREPARED_V1, Q.HERE/'qualification/manifest.json']", assembler)
        self.assertIn("pre-c3-c4-freeze", assembler)


class RevisionSlices(P.OwnedFixture):
    def setUp(self):
        super().setUp()
        self.local = self.root/R.REVIEW
        self.local.mkdir(parents=True)
        self.control = self.root/"unit-control"
        self.control.mkdir(mode=0o700)
        self.history = [{"path": "unit-history/"+str(i), "sha256": str(i).zfill(64)} for i in range(64)]
        self.recovery = {"fixture_only": True}
        self.now = datetime.now(timezone.utc)
        self.v1 = dict(limits=Q.LIMITS, historical_intents=self.history,
            recovery_contract=self.recovery, expires_at=(self.now+timedelta(minutes=12)).isoformat())
        self.v1_path = self.put("unit-control/resource-v1.json", self.v1)
        self.put(R.REVIEW/"scoped_review_r13.py", Path(Q.__file__).read_bytes())
        self.env = dict(Q.__dict__, ROOT=self.root, HERE=self.local, CONTROL=self.control,
            RESOURCE=self.control/"resource-v2.json", PREPARED_V1=self.v1_path,
            PREPARED_V1_SHA=R.digest(self.v1_path.read_bytes()),
            __file__=str(self.local/"scoped_review_r13.py"), g=types.SimpleNamespace(
                **{key: getattr(P.LocalReader, key) for key in
                   ("reference", "decode", "checked", "freeze")},
                MISSION="UNIT_NOT_REAL_ROOT", OWNER_REF={"unit_fixture": True}),
            history=self.history, recovery=self.recovery,
            upper={"expires_at": (self.now+timedelta(hours=1)).isoformat()},
            upper_ref={"unit_fixture": True}, prior_ref={"unit_fixture": True})
        # Exact current functions and post-history slice; no live helpers mocked.
        for name in ("intent", "purpose"):
            exec(code([P.function_tree(Path(Q.__file__), name)], name), self.env)
        prepare = P.function_tree(Path(Q.__file__), "prepare").body
        start = next(i for i, n in enumerate(prepare) if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "now" for t in n.targets))
        self.prepare_code = code(prepare[start:-1], "POST_HISTORY_PREPARE_ONLY")
        validate = P.function_tree(Path(Q.__file__), "validate").body
        start = next(i for i, n in enumerate(validate) if "unspent_prior_identity" in ast.unparse(n))
        self.validate_code = code(validate[start:start+3], "V1_REVISION_CHECKS_ONLY")

    def execute_prepare(self):
        exec(self.prepare_code, self.env)

    def reset_v1(self, **changes):
        self.v1.update(changes)
        self.v1_path.write_bytes(R.encode(self.v1))
        self.env["PREPARED_V1_SHA"] = R.digest(self.v1_path.read_bytes())

    def test_revision_preserves_v1_no_debit_no_expiry_extension(self):
        before = self.v1_path.read_bytes()
        self.execute_prepare()
        value = R.decode((self.control/"resource-v2.json").read_bytes())
        self.assertEqual(self.v1_path.read_bytes(), before)
        self.assertFalse(self.env["intent"]("qualification").exists())
        self.assertEqual(value["limits"], Q.LIMITS)
        self.assertEqual(value["historical_intents"], self.history)
        self.assertEqual(value["superseded_unspent_resource"], P.LocalReader.reference(self.root, self.v1_path))
        self.assertLessEqual(datetime.fromisoformat(value["expires_at"]), datetime.fromisoformat(self.v1["expires_at"]))
        self.assertEqual(value["purposes"]["qualification"]["target_path"],
            str(R.REVIEW/"qualification-r2/manifest.json"))

    def test_wrong_v1_pin_and_existing_H65_reject_no_writes(self):
        expected = self.env["PREPARED_V1_SHA"]
        self.env["PREPARED_V1_SHA"] = "0"*64
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "prior_prepared_revision_unspent"):
            self.execute_prepare()
        self.assertEqual(self.snapshot(), before)
        self.env["PREPARED_V1_SHA"] = expected
        self.put(self.env["intent"]("qualification").relative_to(self.root), b"already spent")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "prior_prepared_revision_unspent"):
            self.execute_prepare()
        self.assertEqual(self.snapshot(), before)

    def test_changed_history_caps_recovery_expired_v1_reject_no_writes(self):
        original = copy.deepcopy(self.v1)
        for changes in ({"historical_intents": self.history[:-1]},
            {"limits": dict(Q.LIMITS, additional_calls=2)},
            {"recovery_contract": {"changed": True}},
            {"expires_at": (self.now-timedelta(seconds=1)).isoformat()}):
            self.v1 = copy.deepcopy(original)
            self.reset_v1(**changes)
            before = self.snapshot()
            with self.assertRaises(ValueError):
                self.execute_prepare()
            self.assertEqual(self.snapshot(), before)

    def test_validate_revision_rejects_expiry_extension_wrong_pin_history(self):
        self.execute_prepare()
        value = R.decode((self.control/"resource-v2.json").read_bytes())
        self.env["value"] = value
        exec(self.validate_code, self.env)
        for changed in (dict(value, expires_at=(self.now+timedelta(hours=2)).isoformat()),
            dict(value, superseded_unspent_resource={"path": "wrong", "sha256": "0"*64}),
            dict(value, historical_intents=self.history[:-1])):
            self.env["value"] = changed
            before = self.snapshot()
            with self.assertRaises(ValueError):
                exec(self.validate_code, self.env)
            self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
