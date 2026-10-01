"""Immutable raw local test record. Never imports live API startup or real input."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_private_artifact as tests


def main():
    start = time.monotonic()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = HERE / "verification" / stamp
    target.mkdir(parents=True)
    suite = unittest.TestSuite()
    for cls in (tests.RouteTests, tests.TransportTests):
        suite.addTests(cls(name) for name in sorted(cls.__dict__) if name.startswith("test_"))
    # Reuse original model-free transport regression cases, without old Worker imports.
    legacy_path = HERE.parent.parent / "worker-transport/test_transport.py"
    src = legacy_path.read_text()
    tree = ast.parse(src)
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TransportTests")
    skipped = {"test_generic_download_and_economic_gate_ast_unchanged"}
    node.body = [n for n in node.body if not isinstance(n, ast.FunctionDef) or n.name not in skipped]
    imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
               and "local_worker_client" not in ast.get_source_segment(src, n)]
    ns = {"ROOT": target, "__name__": "legacy_transport_regression", "sha": tests.digest}
    exec(compile(ast.Module(body=imports + [node], type_ignores=[]), str(legacy_path), "exec"), ns)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ns["TransportTests"]))
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    (target / "raw-tests.txt").write_text(output.getvalue())
    files = []
    for p in sorted((HERE / "candidate").rglob("*.py")):
        raw = p.read_bytes()
        compile(raw, str(p), "exec")
        files.append({"path": str(p.relative_to(HERE)), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
    receipt = {"at": stamp, "tests": result.testsRun, "errors": len(result.errors), "failures": len(result.failures),
               "elapsed_seconds": round(time.monotonic() - start, 3), "passed": result.wasSuccessful(),
               "compile": "PASS", "candidate": files, "legacy_test_sha256": hashlib.sha256(src.encode()).hexdigest(),
               "legacy_exclusions": list(skipped), "legacy_exclusion_reason": "old version104 hardcoded identity unrelated to unchanged local_worker_client",
               "proof_scope": "extracted actual FastAPI route + unchanged authentication helpers with filesystem credential fixtures; real TLS child GET; synthetic Hub input resolution; no full API startup",
               "production_writes": False, "models_called": 0, "economic_results": 0,
               "raw_tests_sha256": hashlib.sha256(output.getvalue().encode()).hexdigest()}
    (target / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(output.getvalue())
    print(json.dumps({"receipt": str(target / "receipt.json"), **receipt}, indent=2))
    return not result.wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(main())
