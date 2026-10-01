"""Offline review harness; original tests are read-only, writes stay here."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parent
FROZEN = C / "supply-frozen-r2"
MODULES = ("research_development_supply_contract", "research_development_supply",
           "artifact_rebind_template", "research_development_materializer",
           "research_development_publication")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def bootstrap():
    manifest = json.loads((FROZEN / "manifest.json").read_bytes())
    for row in manifest["files"]:
        assert hashlib.sha256((FROZEN / row["name"]).read_bytes()).hexdigest() == row["sha256"], row
    sys.path.insert(0, str(C / "source/10_scripts"))
    sys.path.insert(0, str(C / "supply-materializer"))
    for name in MODULES:
        load(name, FROZEN / (name + ".py"))
    return manifest


def existing_tests():
    suite = unittest.TestSuite()
    for name in ("test_contract", "test_request_binding", "test_profile_proof",
                 "test_materializer_settlement", "test_publication"):
        module = load(name, C / "supply-tests" / (name + ".py"))
        module.HERE = HERE
        if hasattr(module, "CANDIDATE"):
            module.CANDIDATE = FROZEN
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
    return suite


if __name__ == "__main__":
    manifest = bootstrap()
    suite = existing_tests()
    load("repair_allocation128", C / "repair_allocation128.py")
    repair_tests = load("test_repair_allocation128", C / "test_repair_allocation128.py")
    suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(repair_tests))
    extra = load("review_reproductions", HERE / "review_reproductions.py")
    suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(extra))
    buffer = io.StringIO()
    result = unittest.TextTestRunner(stream=buffer, verbosity=2).run(suite)
    identities = {name: {"path": str(Path(sys.modules[name].__file__).relative_to(C)),
                         "sha256": hashlib.sha256(Path(sys.modules[name].__file__).read_bytes()).hexdigest()}
                  for name in MODULES}
    assert all(row["path"].startswith("supply-frozen-r2/") for row in identities.values())
    bootstrap()
    run = HERE / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    run.mkdir(parents=True)
    raw = buffer.getvalue()
    (run / "unittest.txt").write_text(raw)
    output = {"tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "skipped": len(result.skipped), "frozen_module_identities": identities,
              "bundle_manifest": manifest, "raw_log_sha256": hashlib.sha256(raw.encode()).hexdigest(),
              "reproductions": extra.OBSERVATIONS,
              "production_writes": 0, "paid_calls": 0, "economic_dispatches": 0,
              "formal_acceptance": False, "scope": "Offline Builder code challenge; synthetic state only"}
    (run / "result.json").write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    print(raw)
    print("RESULT=" + str(run / "result.json"))
    raise SystemExit(0 if result.wasSuccessful() else 1)
