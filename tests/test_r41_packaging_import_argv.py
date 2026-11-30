"""Importing the r41 packaging checks must leave the caller's sys.argv alone, whether the import succeeds or fails."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
RUNNER = ["pytest", "-q", "-k", "selected_case", "--maxfail=1"]


def load():
    spec = importlib.util.spec_from_file_location("r41_packaging_probe", HERE / "test_r41_cost_application_packaging.py")
    module = importlib.util.module_from_spec(spec)
    return spec, module


class ImportKeepsCallerArgv(unittest.TestCase):
    def probe(self, fail):
        spec, module = load()
        argv, real, seen = list(RUNNER), importlib.util.spec_from_file_location, []

        def find(name, *args, **kw):
            seen.append(list(sys.argv))
            if fail:
                raise RuntimeError("fixture import failed")
            return real(name, *args, **kw)
        with mock.patch.object(sys, "argv", argv), mock.patch.object(importlib.util, "spec_from_file_location", find):
            if fail:
                with self.assertRaisesRegex(RuntimeError, "fixture import failed"):
                    spec.loader.exec_module(module)
            else:
                spec.loader.exec_module(module)
            self.assertIs(sys.argv, argv)                    # the same list object, not an equal copy
            self.assertEqual(argv, RUNNER)
        self.assertEqual(seen[0], ["pytest", "--repo", str(HERE.parent)])  # the fixture is handed only its own
        return module

    def test_successful_import_restores_the_callers_argv(self):
        module = self.probe(fail=False)
        self.assertTrue(issubclass(module.Packaging, unittest.TestCase))

    def test_failed_import_restores_the_callers_argv(self):
        self.probe(fail=True)


if __name__ == "__main__":
    unittest.main()
