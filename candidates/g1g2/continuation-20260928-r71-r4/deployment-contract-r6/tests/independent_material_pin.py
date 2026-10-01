"""Independent one-pin hypothesis tests; local fixtures only, not native acceptance."""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D74 = HERE.parents[1]
SOURCE = D74 / "governance-site-r4/research_development_operational_allocation.py"
FIXTURE = D74 / "governance/test_operational_allocation.py"
SUPPLY = D74 / "observed-history-r5/candidate/research_development_supply.py"
OLD = "fa8a5124f4a3b1d4e24fc50fd385a378f4d96b0c4d2baa085fe7039b6744b273"
NEW = "2f3d49381175608017265cdea7eb302de0b1faf73abc097ba61bc9fc1b946043"
PINNED = {SOURCE: "6d18e4acf3298298da9f2e740a7a94bdf4b6f48b5dfb8b9f31d68fe5a0f66ce5",
          FIXTURE: "c85e801bebc29504d6331110da239b511b2cc20539d4354ee12d9a7f1bf5b81e", SUPPLY: NEW}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pins():
    for path, expected in PINNED.items():
        assert sha(path.read_bytes()) == expected, str(path)


pins()
BASE_RAW = SOURCE.read_bytes()
assert BASE_RAW.count(OLD.encode()) == 1
FIXED_RAW = BASE_RAW.replace(OLD.encode(), NEW.encode())
tree = ast.parse(FIXTURE.read_bytes())


class RedirectFixture(ast.NodeTransformer):
    def visit_BinOp(self, node):
        if (isinstance(node.op, ast.Div) and isinstance(node.left, ast.Name)
                and node.left.id == "HERE" and isinstance(node.right, ast.Constant)
                and node.right.value == "test-runs"):
            return ast.copy_location(ast.Name(id="INDEPENDENT_TEST_ROOT", ctx=ast.Load()), node)
        return self.generic_visit(node)


tree = ast.fix_missing_locations(RedirectFixture().visit(tree))
T = types.ModuleType("retained_governance_fixture")
T.__file__ = str(FIXTURE)
T.INDEPENDENT_TEST_ROOT = HERE
exec(compile(tree, str(FIXTURE), "exec"), T.__dict__)
assert sha(Path(T.A.__file__).read_bytes()) == PINNED[SOURCE]
R5 = types.ModuleType("independent_r5_supply")
R5.__file__ = str(SUPPLY)
exec(compile(SUPPLY.read_bytes(), str(SUPPLY), "exec"), R5.__dict__)
OBSERVATIONS = []


class PinTests(T.OperationalAllocationTests):
    def setUp(self):
        super().setUp()
        self.receipt = self.register()
        self.policy = T.S.load(self.root / T.A.POLICY_PATH)
        self.plan = T.S.load(self.root / T.A.INTENT_PATH)
        self.old_supply = (self.root / "10_scripts/research_development_supply.py").read_bytes()
        self.write("10_scripts/research_development_supply.py", SUPPLY.read_bytes())
        fixed = dict(T.A.MATERIAL_PINS, **{"research_development_supply.py": NEW})
        self.stub(T.A, "MATERIAL_PINS", fixed)

    def material(self):
        return T.A.material_ready(self.root, self.bindings, self.policy)

    def admission(self):
        class Clock:
            @staticmethod
            def now(tz):
                return T.NOW
        with patch.object(T.A, "datetime", Clock):
            return R5.policy_from_registry(self.root, T.NOW)

    def test_delta_one_pin_and_positive_same_descriptor(self):
        before, after = ast.parse(BASE_RAW), ast.parse(FIXED_RAW)
        changes = []
        for a, b in zip(ast.walk(before), ast.walk(after)):
            if isinstance(a, ast.Constant) and isinstance(b, ast.Constant) and a.value != b.value:
                changes.append((a.value, b.value))
        self.assertEqual(changes, [(OLD, NEW)])
        snapshot = self.snapshot()
        self.assertEqual(self.material(), self.plan["initial_material"])
        selected, _ = self.admission()
        self.assertEqual(selected, self.policy)
        self.assertEqual(snapshot, self.snapshot())

    def test_original_pin_reproduces_exact_reference_hash_failure(self):
        with patch.dict(T.A.MATERIAL_PINS, {"research_development_supply.py": OLD}):
            T.A.verify_operational_policy(self.root, self.policy,
                T.S.load(self.root / T.S.REGISTRY), for_admission=False)
            with self.assertRaisesRegex(ValueError, "^material_reopen:reference_hash$"):
                self.admission()
        self.assertEqual(self.material(), self.plan["initial_material"])

    def test_old_or_unknown_supply_bytes_rejected_without_state_writes(self):
        target = "10_scripts/research_development_supply.py"
        for raw in (self.old_supply, SUPPLY.read_bytes() + b"\n", b"unknown source"):
            with self.subTest(sha256=sha(raw)):
                self.write(target, raw)
                before = self.snapshot()
                with self.assertRaisesRegex(ValueError, "^material_reopen:reference_hash$"):
                    self.material()
                self.assertEqual(before, self.snapshot())

    def test_all_other_material_pins_remain_exact(self):
        for name in T.A.MATERIAL_PINS:
            if name == "research_development_supply.py":
                continue
            with self.subTest(name=name):
                path = self.root / "10_scripts" / name
                raw = path.read_bytes()
                path.write_bytes(raw + b"\n")
                try:
                    with self.assertRaisesRegex(ValueError, "reference_hash"):
                        self.material()
                finally:
                    path.write_bytes(raw)

    def test_replay_no_new_allocation_no_reenable_no_redate(self):
        before = self.snapshot()
        result = self.register(now=T.NOW + T.timedelta(days=10))
        self.assertTrue(result["replay"])
        self.assertFalse(result["registry_mutated"])
        self.assertEqual(result["expires_at"], self.receipt["expires_at"])
        self.assertEqual(before, self.snapshot())
        registry = T.S.load(self.root / T.S.REGISTRY)
        registry["development_supply"]["enabled"] = False
        self.put(str(T.S.REGISTRY), registry)
        before = self.snapshot()
        self.register()
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.plan["predecessor_reserved"], T.S.load(self.root / T.A.INTENT_PATH)["predecessor_reserved"])

    def test_original_frozen_policy_receipt_history_guards_unchanged(self):
        registry = T.S.load(self.root / T.S.REGISTRY)
        changed = copy.deepcopy(self.policy)
        changed["budget"]["max_proposals"] += 1
        with self.assertRaisesRegex(ValueError, "registered_policy_identity"):
            T.A.verify_operational_policy(self.root, changed, registry, for_admission=False)
        cases = [(T.A.INTENT_PATH, lambda obj: obj["policy"]["budget"].update(max_proposals=3)),
                 (T.A.RECEIPT_PATH, lambda obj: obj.update(reserved_worker_seconds=0))]
        for rel, mutate in cases:
            with self.subTest(path=str(rel)):
                path = self.root / rel
                raw = path.read_bytes()
                value = T.S.load(path)
                mutate(value)
                self.put(str(rel), value)
                try:
                    with self.assertRaises(ValueError):
                        T.A.verify_operational_policy(self.root, self.policy, registry, for_admission=False)
                finally:
                    path.write_bytes(raw)
        old_ref = self.plan["history"]["source_references"][0]
        path = self.root / old_ref["path"]
        raw = path.read_bytes()
        path.write_bytes(raw + b" ")
        try:
            with self.assertRaisesRegex(ValueError, "reference_hash"):
                T.A.verify_operational_policy(self.root, self.policy, registry, for_admission=False)
        finally:
            path.write_bytes(raw)

    def test_loaded_other_path_rejected_but_disk_is_not_inmemory_attestation(self):
        fake = self.root / "loaded/research_material_projection.py"
        fake.parent.mkdir()
        fake.write_bytes(b"# unqualified loaded source\n")
        with patch.object(T.P, "__file__", str(fake)):
            with self.assertRaisesRegex(ValueError, "loaded_material_source_identity"):
                self.material()
        source = self.root / "loaded/research_development_operational_allocation.py"
        source.write_bytes(BASE_RAW)
        stale = types.ModuleType("stale_allocation")
        stale.__file__ = str(source)
        exec(compile(BASE_RAW, str(source), "exec"), stale.__dict__)
        source.write_bytes(FIXED_RAW)
        self.assertEqual(sha(source.read_bytes()), sha(FIXED_RAW))
        self.assertEqual(stale.MATERIAL_PINS["research_development_supply.py"], OLD)
        with self.assertRaisesRegex(ValueError, "reference_hash"):
            stale.material_ready(self.root, self.bindings, self.policy)
        OBSERVATIONS.append({"case": "same_path_replaced_not_reloaded", "disk_sha256": sha(FIXED_RAW),
                             "loaded_supply_pin": OLD, "result": "stale process remains fail closed"})
        with patch.object(T.P, "verify_material_projection", side_effect=RuntimeError("in_memory_function_reached")):
            # File pin passes before reaching this deliberately changed function.
            # This characterizes identity scope, not acceptance of wrong material.
            with self.assertRaisesRegex(RuntimeError, "in_memory_function_reached"):
                self.material()
        OBSERVATIONS.append({"case": "loaded_check_limit", "disk_hash_does_not_attest_function_code": True,
                             "new_delta": False, "requires": "fresh process identity and actual invocation proof"})


names = [name for name in PinTests.__dict__ if name.startswith("test_")]
suite = unittest.TestSuite(PinTests(name) for name in names)
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
pins()
report = {"scope": "independent local one-pin delta tests, not Hermes/native acceptance",
          "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
          "pins": {str(p): h for p, h in PINNED.items()}, "expected_minimal_candidate_sha256": sha(FIXED_RAW),
          "raw_unittest_output": stream.getvalue(), "observations": OBSERVATIONS,
          "real": ["operational allocation functions", "R5 supply policy_from_registry", "retained decision/policy/material bytes",
                   "real reference hash checks", "material projection verification", "fixture registration locks/CAS/frozen replay"],
          "doubles": ["unavailable original intake payload reads", "controller terminal result", "desired Worker readback",
                      "historical requests/settlements/registration fixture", "clock", "one-pin dict patch only"],
          "writes": "only this tests directory", "Hub": False, "candidate_edits": False}
report["prior_r1"] = "retained raw: six tests passed; final loaded-boundary test altered fingerprint and actual material verifier rejected projection_recompute_mismatch, a harness expectation error, not a production regression"
with (HERE / "independent-receipt-r2.json").open("x") as output:
    json.dump(report, output, indent=2)
print(stream.getvalue(), end="")
print(json.dumps({k: v for k, v in report.items() if k not in ("raw_unittest_output", "pins")}))
raise SystemExit(0 if result.wasSuccessful() else 1)
