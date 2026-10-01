"""Reuse seven existing synthetic custody tests against this exact candidate."""
import importlib.util
import io
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
import test_live_preflight as P

PATH = P.MISSION / "research-operating-20260913/worker/test_paired_worker.py"
spec = importlib.util.spec_from_file_location("scoped_legacy_fixture", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert mod.W is P.W
NAMES = ["test_success_and_same_claim_replay", "test_partial_upload_resumes_original_only",
         "test_new_claim_cannot_repeat_allocation", "test_timeout_settled_no_retry",
         "test_original_atomic_result_recovered_without_reexecution",
         "test_crash_without_output_never_reruns", "test_torn_derived_receipts_recover_preserving_original"]


def main():
    before = {str(p): P.W.sha(p.read_bytes()) for p in (PATH, P.REAL, *sorted((HERE / "candidate").glob("*.py")))}
    factory = tempfile.TemporaryDirectory
    def isolated(*args, **kwargs):
        kwargs["dir"] = HERE
        return factory(*args, **kwargs)
    stream = io.StringIO()
    with patch.object(tempfile, "TemporaryDirectory", isolated):
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.TestSuite(mod.WorkerTests(name) for name in NAMES))
    unchanged = before == {path: P.W.sha(Path(path).read_bytes()) for path in before}
    report = {"status": "PASS" if result.wasSuccessful() and unchanged else "FAIL",
        "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "raw": stream.getvalue(), "fixture_source_sha256": P.W.sha(PATH.read_bytes()),
        "input_hashes": before, "inputs_unchanged": unchanged,
        "adaptation": "Import exact candidate; place temporary directories under worker/. Test assertions unchanged.",
        "data": "EXISTING_SYNTHETIC_FIXTURE_ONLY", "real73_calculated": False,
        "production_mutation": False, "formal_acceptance": False}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with (HERE / ("legacy-tests-" + stamp + ".json")).open("x") as handle:
        json.dump(report, handle, indent=2); handle.write("\n")
    print(stream.getvalue())
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
