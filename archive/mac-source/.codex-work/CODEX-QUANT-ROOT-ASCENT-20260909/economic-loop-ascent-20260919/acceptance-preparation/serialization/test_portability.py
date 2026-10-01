"""Path-policy regression tests. No production paths are opened or modified."""
import ast
import importlib.machinery
import os
from pathlib import Path
import tempfile
import unittest

from run_offline_linux import BASE, ReadPolicy, runtime_paths


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="portability-", dir=BASE / ".tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.prod = self.root / "opt/quant-fabric"
        self.bundle = self.root / "copied-bundle"
        self.stdlib = self.prod / "06_services/python/runtime/lib/python3.11"
        self.site = self.prod / "06_services/hermes/venv/lib/python3.11/site-packages"
        self.archive = self.stdlib.parent / "python311.zip"
        self.frozen = self.bundle / "run_offline.py"
        for path in (self.bundle, self.stdlib, self.site):
            path.mkdir(parents=True)
        self.policy = ReadPolicy(self.bundle, (self.stdlib, self.site), (self.archive,),
                                 production=self.prod, immutable=(self.frozen,))

    def test_01_exact_old_guard_reproduces_hub_stdlib_rejection(self):
        tree = ast.parse((BASE / "run_offline.py").read_text())
        guard = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == "confined")
        scope = {"Path": Path, "os": os, "BASE": self.bundle,
                 "audit": {"blocked_operations": [], "fixture_key_reads": 0}}
        exec(compile(ast.Module(body=[guard], type_ignores=[]), "old-guard-only", "exec"), scope)
        hub_library = "/opt/quant-fabric/06_services/python/runtime/lib/python3.11"
        with self.assertRaisesRegex(PermissionError, "production_path_access"):
            scope["confined"]("open", (hub_library + "/uuid.py", "r", os.O_RDONLY))
        successor = ReadPolicy(self.bundle, (hub_library,))
        self.assertIsNone(successor.open_reason(hub_library + "/uuid.py", "r", os.O_RDONLY))

    def test_02_stdlib_source_read_allowed(self):
        self.assertIsNone(self.policy.open_reason(self.stdlib / "uuid.py", "r", os.O_RDONLY))

    def test_03_stdlib_bytecode_read_allowed(self):
        self.assertIsNone(self.policy.open_reason(self.stdlib / "__pycache__/uuid.cpython-311.pyc", "rb", 0))

    def test_04_native_runtime_extension_read_allowed(self):
        self.assertIsNone(self.policy.open_reason(self.stdlib / "lib-dynload/_uuid.cpython-311-x86_64-linux-gnu.so", "rb", 0))

    def test_05_interpreter_site_package_source_read_allowed(self):
        self.assertIsNone(self.policy.open_reason(self.site / "dependency/__init__.py", "r", 0))

    def test_06_exact_stdlib_archive_only(self):
        self.assertIsNone(self.policy.open_reason(self.archive, "rb", 0))
        self.assertEqual(self.policy.open_reason(self.archive.with_name("other.zip"), "rb", 0), "production_path_access")

    def test_07_all_runtime_write_modes_denied(self):
        for mode in ("w", "a", "x", "r+", "r+b", "w+b"):
            with self.subTest(mode=mode):
                self.assertEqual(self.policy.open_reason(self.stdlib / "uuid.py", mode, 0), "write_outside_serialization_scope")
        for flags in (os.O_WRONLY, os.O_RDWR, os.O_CREAT, os.O_TRUNC, os.O_APPEND):
            with self.subTest(flags=flags):
                self.assertEqual(self.policy.open_reason(self.stdlib / "uuid.py", None, flags), "write_outside_serialization_scope")

    def test_08_production_data_denied_even_python_suffix(self):
        for rel in ("04_reports/result.json", "14_ledgers/canonical.jsonl", "09_configs/private.py",
                    "00_root_seed/active_root_package.json", "06_services/private.py"):
            with self.subTest(path=rel):
                self.assertEqual(self.policy.open_reason(self.prod / rel, "r", 0), "production_path_access")

    def test_09_real_key_denied_before_runtime_exception(self):
        for parent in (self.prod / "09_configs", self.stdlib, self.site, self.bundle):
            with self.subTest(parent=str(parent)):
                self.assertEqual(self.policy.open_reason(parent / "canonical_delivery_acceptance.key", "r", 0), "non_fixture_key_access")

    def test_10_only_temporary_fixture_key_allowed(self):
        path = self.bundle / ".tmp/synthetic-case/09_configs/canonical_delivery_acceptance.key"
        self.assertIsNone(self.policy.open_reason(path, "r", 0))
        self.assertIsNone(self.policy.open_reason(path, "w", os.O_CREAT | os.O_WRONLY))

    def test_11_runtime_noncode_data_denied(self):
        for name in ("private.json", ".env", "economic-results.csv", "payload.key", "README.md"):
            with self.subTest(name=name):
                self.assertEqual(self.policy.open_reason(self.stdlib / name, "r", 0), "production_path_access")

    def test_12_sibling_prefix_and_parent_escape_denied(self):
        for path in (self.stdlib.with_name("python3.11-other") / "uuid.py",
                     self.stdlib / "../../private.py"):
            with self.subTest(path=str(path)):
                self.assertEqual(self.policy.open_reason(path, "r", 0), "production_path_access")

    def test_13_runtime_symlink_to_production_data_denied(self):
        target = self.prod / "04_reports/private.py"
        target.parent.mkdir(parents=True)
        target.write_text("SYNTHETIC DATA ONLY")
        link = self.stdlib / "innocent.py"
        link.symlink_to(target)
        self.assertEqual(self.policy.open_reason(link, "r", 0), "production_path_access")

    def test_14_fixture_symlink_to_production_key_denied(self):
        target = self.prod / "09_configs/canonical_delivery_acceptance.key"
        link = self.bundle / "source.py"
        link.symlink_to(target)
        self.assertEqual(self.policy.open_reason(link, "r", 0), "non_fixture_key_access")

    def test_15_runtime_mutations_denied_including_dir_fd(self):
        self.assertEqual(self.policy.mutation_reason(self.stdlib / "uuid.py"), "mutation_outside_serialization_scope")
        fd = os.open(self.stdlib, os.O_RDONLY)
        try:
            self.assertEqual(self.policy.mutation_reason("uuid.py", fd), "mutation_outside_serialization_scope")
        finally:
            os.close(fd)

    def test_16_frozen_inputs_readonly(self):
        self.assertIsNone(self.policy.open_reason(self.frozen, "r", 0))
        self.assertEqual(self.policy.open_reason(self.frozen, "w", os.O_WRONLY), "frozen_input_write")
        self.assertEqual(self.policy.mutation_reason(self.frozen), "frozen_input_mutation")

    def test_17_production_fixture_location_refused(self):
        with self.assertRaisesRegex(ValueError, "outside production"):
            ReadPolicy(self.prod / "04_reports/staged-test", (self.stdlib,), production=self.prod)

    def test_18_broad_runtime_roots_refused(self):
        for root in (Path("/"), self.prod):
            with self.subTest(root=str(root)), self.assertRaisesRegex(ValueError, "library directories"):
                ReadPolicy(self.bundle, (root,), production=self.prod)

    def test_19_actual_interpreter_runtime_is_discovered(self):
        roots, archives = runtime_paths()
        policy = ReadPolicy(self.bundle, roots, archives)
        self.assertTrue(roots)
        for root in roots:
            self.assertIsNone(policy.open_reason(root / "uuid.py", "r", 0))
            self.assertNotEqual(root, Path("/"))

    def test_20_unrelated_external_read_remains_denied(self):
        self.assertEqual(self.policy.open_reason(self.root / "external.py", "r", 0), "untrusted_read")


if __name__ == "__main__":
    unittest.main(verbosity=2)
