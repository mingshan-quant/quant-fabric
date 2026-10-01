"""Run local tests and record their actual output and input hashes here only."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

import numpy
import pandas
import test_fresh_behavior_identity as tests

root = Path(__file__).resolve().parent
suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
output = io.StringIO()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
inputs = [root / "fresh_behavior_identity.py", root / "test_fresh_behavior_identity.py",
          root / "verify_local.py", tests.DSL,
          tests.W / "preimage/research_development_supply_contract.py",
          tests.W / "r10-child01-economic-raw.json",
          tests.W / "economic-truth/raw-recomputation.json"]
receipt = {
    "scope": "LOCAL_ONLY_BUILDER_TEST_NOT_PRODUCTION_ACCEPTANCE",
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "python": sys.version, "numpy": numpy.__version__, "pandas": pandas.__version__,
    "tests_run": result.testsRun, "failures": len(result.failures),
    "errors": len(result.errors), "successful": result.wasSuccessful(),
    "output": output.getvalue(),
    "files": [{"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
               "bytes": p.stat().st_size} for p in inputs],
}
(root / "test-results.json").write_text(json.dumps(receipt, indent=2) + "\n")
print(output.getvalue(), end="")
print("RESULT_SHA256=" + hashlib.sha256((root / "test-results.json").read_bytes()).hexdigest())
raise SystemExit(0 if result.wasSuccessful() else 1)
