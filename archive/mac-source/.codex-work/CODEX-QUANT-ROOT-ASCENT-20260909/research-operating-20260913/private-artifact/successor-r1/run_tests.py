"""R2 consumer-parity successor; prior freeze and tests remain unchanged."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
import test_private_artifact as tests


def load(name):
    path = HERE / "candidate/10_scripts" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tests.private = load("private_paired_artifact")
tests.contract = load("paired_research_contract")


class ParityTests(tests.RouteTests):
    def test_hub_public_alias_never_blessed_when_api_rejects(self):
        task = self.f.task()
        alias = self.f.store / "qf_research_artifact_ALIASED.json"
        task["params"]["paired_input"]["url"] = "https://hub.invalid/api/research-artifact/" + alias.name
        for mode in ("symlink", "hardlink"):
            with self.subTest(mode=mode):
                if mode == "symlink": alias.symlink_to(self.f.directory / self.f.filename)
                else: os.link(self.f.directory / self.f.filename, alias)
                self.assertEqual(self.f.client.get("/api/research-artifact/" + alias.name).status_code, 404)
                with self.assertRaises(ValueError):
                    tests.contract.input_bundle(task, self.f.root, quality=False)
                alias.unlink()

    def test_shared_public_read_respects_consumer_limit_not_new_http_limit(self):
        self.assertEqual(tests.private.read_public(self.f.store, self.f.public_name), b'{"legacy":true}\n')
        with self.assertRaises(ValueError):
            tests.private.read_public(self.f.store, self.f.public_name, limit=3)


def main():
    start = time.monotonic()
    target = HERE / "verification" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target.mkdir(parents=True)
    suite = unittest.TestSuite()
    for cls in (tests.RouteTests, tests.TransportTests, ParityTests):
        suite.addTests(cls(name) for name in sorted(cls.__dict__) if name.startswith("test_"))
    legacy = BASE.parent.parent / "worker-transport/test_transport.py"
    src = legacy.read_text(); tree = ast.parse(src)
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TransportTests")
    skip = "test_generic_download_and_economic_gate_ast_unchanged"
    node.body = [n for n in node.body if not isinstance(n, ast.FunctionDef) or n.name != skip]
    imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
               and "local_worker_client" not in ast.get_source_segment(src, n)]
    ns = {"ROOT": target, "__name__": "legacy_transport_regression", "sha": tests.digest}
    exec(compile(ast.Module(body=imports + [node], type_ignores=[]), str(legacy), "exec"), ns)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ns["TransportTests"]))
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    (target / "raw-tests.txt").write_text(output.getvalue())
    rows = []
    for p in sorted((HERE / "candidate").rglob("*.py")):
        data = p.read_bytes(); compile(data, str(p), "exec")
        rows.append({"path": str(p.relative_to(HERE)), "sha256": tests.digest(data), "bytes": len(data)})
    receipt = {"tests": result.testsRun, "pass": result.wasSuccessful(), "failures": len(result.failures),
               "errors": len(result.errors), "elapsed_seconds": round(time.monotonic() - start, 3),
               "candidate": rows, "test_source_sha256": tests.digest(Path(tests.__file__).read_bytes()),
               "legacy_test_sha256": tests.digest(src.encode()), "legacy_exclusions": [skip],
               "legacy_exclusion_reason": "historical104 combined AST/version assertion; Main115 compares its real local_worker_client separately",
               "raw_tests_sha256": tests.digest(output.getvalue().encode()),
               "real_pnl": False, "hub_write": False, "protected_data_read": False}
    (target / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"receipt": str(target / "receipt.json"), **receipt}, indent=2))
    if not result.wasSuccessful(): print(output.getvalue())
    return not result.wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(main())
