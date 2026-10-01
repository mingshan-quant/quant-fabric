"""Record local-only classifier tests and proof, without executing any task."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

import test_research_proposal_rejection as tests
from research_proposal_rejection import verified_malformed_proposal

root = Path(__file__).resolve().parent
out = io.StringIO()
result = unittest.TextTestRunner(stream=out, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromModule(tests))
paths = [root / "research_proposal_rejection.py", root / "test_research_proposal_rejection.py",
         root / "verify_local.py", tests.RAW_PATH, tests.REQUEST_PATH,
         root.parent / "preimage/research_development_supply.py"]
receipt = {"scope": "LOCAL_BUILDER_TEST_NOT_INDEPENDENT_ACCEPTANCE",
           "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "python": sys.version, "tests_run": result.testsRun,
           "failures": len(result.failures), "errors": len(result.errors),
           "successful": result.wasSuccessful(), "output": out.getvalue(),
           "real_raw_classification": verified_malformed_proposal(tests.EV, tests.EXPECTED),
           "files": [{"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                      "bytes": p.stat().st_size} for p in paths]}
(root / "test-results.json").write_text(json.dumps(receipt, indent=2) + "\n")
print(out.getvalue(), end="")
for path in (root / "research_proposal_rejection.py", root / "test_research_proposal_rejection.py", root / "test-results.json"):
    print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())
raise SystemExit(0 if result.wasSuccessful() else 1)
