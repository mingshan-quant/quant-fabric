"""Isolated loader budget, identity gates and frozen source ABI tests.

Only temporary files, harmless fixture entrypoints and fixed pure imports run.
No API import, engine, SDK, network, governance execution or production writes.
"""
import argparse
import ast
import hashlib
import importlib
import importlib.util
import inspect
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

OPTIONS = None


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = OPTIONS.freeze.resolve()
        cls.bootstrap = load_file("candidate_bootstrap", cls.directory / "final/research_consumer_bootstrap.py")
        cls.old = load_file("old_bootstrap", cls.directory / "preimages/research_consumer_bootstrap.py")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "10_scripts").mkdir()
        self.meta, self.path, self.argv = list(sys.meta_path), list(sys.path), list(sys.argv)
        self.modules = dict(sys.modules)
        self.addCleanup(self.restore)

    def restore(self):
        sys.meta_path[:] = self.meta
        sys.path[:] = self.path
        sys.argv[:] = self.argv
        for name in set(sys.modules) - set(self.modules):
            del sys.modules[name]
        for name, module in self.modules.items():
            if sys.modules.get(name) is not module:
                sys.modules[name] = module

    def fixture(self, count, size=None):
        pins = {}
        raw = b"VALUE = 17\n" if size is None else b" " * size
        for i in range(count):
            name = "qf_loader_fixture_" + str(i) + ".py"
            (self.root / "10_scripts" / name).write_bytes(raw)
            pins[name] = sha(raw)
        return pins

    def reject(self, pins, reason, owners=None):
        before = list(sys.meta_path)
        with self.assertRaisesRegex(RuntimeError, reason):
            self.bootstrap.install(self.root, pins, owners)
        self.assertEqual(sys.meta_path, before)

    def test_legacy_and_expanded_file_bound(self):
        for count in (1, 24, 32, 33, 35, 36):
            with self.subTest(count=count):
                finder = self.bootstrap.install(self.root, self.fixture(count))
                sys.meta_path.remove(finder)
        self.assertEqual(self.bootstrap.MAX_SOURCE_FILES, 36)
        self.reject({}, "closure_bound")
        self.reject(self.fixture(37), "closure_bound")
        with self.assertRaisesRegex(RuntimeError, "closure_bound"):
            self.old.install(self.root, self.fixture(36))

    def test_per_source_exact_limit_and_oversized(self):
        finder = self.bootstrap.install(self.root, self.fixture(1, 524288))
        sys.meta_path.remove(finder)
        self.reject(self.fixture(1, 524289), "source_bound")

    def test_aggregate_old_byte_budget_exact_and_over(self):
        pins = self.fixture(36, 1)
        # Keep 36 physical entries and exactly the old 32 * 512 KiB budget.
        for i in range(32):
            size = 524288 - (4 if i == 31 else 0)
            name = "qf_loader_fixture_" + str(i) + ".py"
            raw = b" " * size
            (self.root / "10_scripts" / name).write_bytes(raw)
            pins[name] = sha(raw)
        finder = self.bootstrap.install(self.root, pins)
        sys.meta_path.remove(finder)
        name = "qf_loader_fixture_31.py"
        raw = (self.root / "10_scripts" / name).read_bytes() + b" "
        (self.root / "10_scripts" / name).write_bytes(raw)
        pins[name] = sha(raw)
        self.reject(pins, "closure_bytes")
        self.assertEqual(self.bootstrap.MAX_CLOSURE_BYTES, 16777216)

    def test_path_name_missing_and_symlink_gates(self):
        pins = self.fixture(1)
        for name in ("../escape.py", "nested/name.py", "bad-name.py", "name.txt"):
            with self.subTest(name=name):
                self.reject({name: "0" * 64}, "source_name")
        name = next(iter(pins))
        file = self.root / "10_scripts" / name
        raw = file.read_bytes()
        file.unlink()
        self.reject(pins, "physical_source")
        target = self.root / "original.py"
        target.write_bytes(raw)
        file.symlink_to(target)
        self.reject(pins, "physical_source")
        linked_root = self.root / "linked"
        linked_root.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "closure_bound"):
            self.bootstrap.install(linked_root, pins)

    def test_hash_and_preloaded_module_gate(self):
        pins = self.fixture(1)
        name = next(iter(pins))
        self.reject({name: "0" * 64}, "source_identity")
        sys.modules[name[:-3]] = types.ModuleType(name[:-3])
        self.reject(pins, "module_already_loaded")

    def test_source_abi_rehash_before_exec_and_no_fallback(self):
        pins = self.fixture(1)
        finder = self.bootstrap.install(self.root, pins)
        name = next(iter(pins))[:-3]
        spec = finder.find_spec(name)
        (self.root / "10_scripts" / (name + ".py")).write_bytes(b"VALUE = 99\n")
        module = importlib.util.module_from_spec(spec)
        with self.assertRaisesRegex(RuntimeError, "source_identity"):
            spec.loader.exec_module(module)
        self.assertFalse(hasattr(module, "VALUE"))
        with self.assertRaisesRegex(RuntimeError, "source_identity"):
            importlib.import_module(name)
        self.assertIsNone(finder.find_spec("not_in_the_pinned_closure"))

    def test_owner_and_entry_gates_and_pinned_execution(self):
        pins = self.fixture(1)
        entry = self.root / "entry.py"
        entry.write_bytes(b"ENTRY_LOADED = True\n")
        owner = self.root / "owner.py"
        owner.write_bytes(b"VALUE = 23\n")
        ref = {"path": str(owner), "sha256": sha(owner.read_bytes())}
        self.reject(pins, "owner_module", {"other": ref})
        self.reject(pins, "owner_path", {"main": dict(ref, path=str(self.root.parent / "outside.py"))})
        self.reject(pins, "source_identity", {"main": dict(ref, sha256="0" * 64)})
        sys.modules["main"] = types.ModuleType("main")
        self.reject(pins, "owner_module", {"main": ref})
        del sys.modules["main"]
        finder = self.bootstrap.install(self.root, pins, {"main": ref})
        main = importlib.import_module("main")
        self.assertEqual(main.VALUE, 23)
        self.assertEqual(main._QF_VERIFIED_SOURCE_SHA, ref["sha256"])
        with self.assertRaisesRegex(RuntimeError, "entry_not_pinned"):
            self.bootstrap.execute_entry(self.root, entry, {}, [])
        with self.assertRaisesRegex(RuntimeError, "entry_scope"):
            self.bootstrap.execute_entry(self.root, self.root.parent / "outside.py", {}, [])
        owners = {"entrypoints": {str(entry): sha(entry.read_bytes())}}
        self.bootstrap.execute_entry(self.root, entry, owners, ["fixed"])
        self.assertEqual(sys.argv, [str(entry), "fixed"])
        entry.write_bytes(b"raise AssertionError('must not run')\n")
        with self.assertRaisesRegex(RuntimeError, "source_identity"):
            self.bootstrap.execute_entry(self.root, entry, owners, [])
        sys.meta_path.remove(finder)

    def test_cli_scope_owner_hash_and_schema_gate(self):
        pins = self.fixture(1)
        entry = self.root / "entry.py"
        entry.write_bytes(b"assert __name__ == '__main__'\n")
        scope, owner = self.root / "scope.json", self.root / "owner.json"
        scope.write_text(json.dumps({"replacement_source_pins": pins}))
        owners = {"schema_version": "research_consumer_owner_scope_v1",
                  "import_modules": {}, "entrypoints": {str(entry): sha(entry.read_bytes())}}
        owner.write_text(json.dumps(owners))
        argv = ["bootstrap", "--root", str(self.root), "--scope", str(scope),
                "--scope-sha256", sha(scope.read_bytes()), "--owner-scope", str(owner),
                "--owner-scope-sha256", sha(owner.read_bytes()), "--entry", str(entry)]
        with patch.object(sys, "argv", argv):
            self.bootstrap.main()
        for index in (6, 10):
            bad = list(argv)
            bad[index] = "0" * 64
            with patch.object(sys, "argv", bad), self.assertRaisesRegex(RuntimeError, "source_identity"):
                self.bootstrap.main()
        owners["schema_version"] = "unqualified"
        owner.write_text(json.dumps(owners))
        bad = list(argv)
        bad[10] = sha(owner.read_bytes())
        with patch.object(sys, "argv", bad), self.assertRaisesRegex(RuntimeError, "owner_scope"):
            self.bootstrap.main()

    def test_existing_source_abi_and_gates_unchanged(self):
        before = ast.parse(inspect.getsource(self.old))
        after = ast.parse(inspect.getsource(self.bootstrap))
        nodes = lambda tree: {n.name: ast.dump(n, include_attributes=False) for n in tree.body
                              if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        old, new = nodes(before), nodes(after)
        self.assertEqual(set(old), set(new))
        for name in set(old) - {"install"}:
            self.assertEqual(old[name], new[name], name)
        self.assertEqual(inspect.signature(self.old.install), inspect.signature(self.bootstrap.install))

    def test_frozen_real_36_closure_and_shared_math_source_abi(self):
        descriptor = json.loads((self.directory / "CLOSURE.json").read_bytes())
        rows = descriptor["flat_sources"]
        self.assertEqual(len(rows), 36)
        self.assertLessEqual(sum(row["size_bytes"] for row in rows.values()), 16777216)
        source = self.directory / "closure/10_scripts"
        shutil.copytree(source, self.root / "10_scripts", dirs_exist_ok=True)
        for name, row in rows.items():
            raw = (source / name).read_bytes()
            self.assertEqual(sha(raw), row["sha256"])
            self.assertEqual(len(raw), row["size_bytes"])
            compile(raw, str(source / name), "exec", dont_inherit=True)
        pins = {name: row["sha256"] for name, row in rows.items()}
        self.bootstrap.install(self.root, pins)
        # Only imports definitions and pure math. No controller/governance/API execution.
        cost = importlib.import_module("qf_freqtrade_cost_consumer")
        custody = importlib.import_module("native_cost_result_custody")
        self.assertTrue(custody.requested({"freqtrade_version": "2026.9"}))
        self.assertFalse(custody.requested({"freqtrade_version": "2026.8"}))
        first = cost.providers()
        second = cost.providers()
        self.assertIs(first[0], second[0])
        self.assertIs(first[1], second[1])
        legacy = importlib.import_module("qf_native_execution_contract")
        self.assertIsNot(legacy, first[1])
        for name in ("qf_freqtrade_core_maintenance", "qf_freqtrade_candidate_health",
                     "qf_freqtrade_candidate_observation", "qf_freqtrade_runtime_binding",
                     "qf_freqtrade_staged_upgrade", "qf_process_scope"):
            module = importlib.import_module(name)
            self.assertEqual(module._QF_VERIFIED_SOURCE_SHA, pins[name + ".py"])
        self.assertEqual(cost._QF_VERIFIED_SOURCE_SHA, pins["qf_freqtrade_cost_consumer.py"])
        self.assertNotIn("local_worker_client", sys.modules)
        self.assertNotIn("freqtrade", sys.modules)
        # The Cloud namespace also retains its independent byte gate.
        cloud = self.root / "10_scripts/freqtrade-cost-v2/qf_native_cashflow_v2.py"
        cloud.write_bytes(cloud.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "cost_provider_drift"):
            cost.providers()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", type=Path, required=True)
    OPTIONS, remaining = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *remaining], verbosity=2)
