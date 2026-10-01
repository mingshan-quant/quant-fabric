"""Capture version-bound raw test evidence, exclusively in supply-tests."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TARGETS = [HERE.parent / "supply" / name for name in (
    "research_development_supply_contract.py", "research_development_supply.py", "research_development_publication.py")]
TARGETS.append(HERE.parent / "source/10_scripts/deterministic_hypothesis_dsl.py")
TARGETS.extend(HERE.parent / "supply-materializer" / name for name in (
    "research_development_materializer.py", "artifact_rebind_template.py", "fixture_inputs.py"))


def identities():
    return {str(path.relative_to(HERE.parent)): hashlib.sha256(path.read_bytes()).hexdigest() for path in TARGETS}


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed_tests = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed_tests.append(test.id())


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    before = identities()
    suite = unittest.defaultTestLoader.discover(str(HERE), pattern="test_*.py")
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2, resultclass=RecordedResult).run(suite)
    after = identities()
    raw = log.getvalue()
    directory = HERE / "runs" / now.strftime("%Y%m%dT%H%M%S.%fZ")
    directory.mkdir(parents=True)
    (directory / "unittest.txt").write_text(raw)
    output = {
        "schema_version": "bounded_offline_engineering_test_v1", "started_at": now.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(), "candidate_before": before,
        "candidate_after": after, "candidate_changed_during_run": before != after,
        "tests_run": result.testsRun, "failure_count": len(result.failures), "error_count": len(result.errors),
        "skip_count": len(result.skipped), "pass_count": len(result.passed_tests), "passed_tests": result.passed_tests,
        "failures": [{"test": t.id(), "traceback": error} for t,error in result.failures],
        "errors": [{"test": t.id(), "traceback": error} for t,error in result.errors],
        "raw_log_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        "formal_acceptance": False, "production_writes": 0, "model_calls": 0,
        "scope": "local fake controllers and fixture state; candidate imports directly",
        "test_files": {str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in sorted(HERE.glob("*.py"))},
    }
    (directory / "result.json").write_text(json.dumps(output, indent=2)+"\n")
    print(raw)
    print("RESULT="+str(directory / "result.json"))
    sys.exit(0 if result.wasSuccessful() and before == after else 1)
