import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("public_trace", HERE / "classify_fixed_tracebacks.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = module.render_candidates()

    def test_exact_full_trace_identifies_guard(self):
        result = module.classify_fingerprint({"observed_bytes": 1532, "observed_sha256": module.EXPECTED_SHA}, self.report)
        self.assertEqual(result["fixed_candidate"], "durable_not_converged_idle")
        self.assertEqual(result["stage"], "SNAPSHOT")
        self.assertTrue(result["pre_intent"])
        self.assertFalse(result["retry_authorized"])

    def test_different_length_refused(self):
        result = module.classify_fingerprint({"observed_bytes": 1531, "observed_sha256": module.EXPECTED_SHA}, self.report)
        self.assertEqual(result["classification"], "UNCLASSIFIED_REDACTED")

    def test_wrong_hash_refused(self):
        result = module.classify_fingerprint({"observed_bytes": 1532, "observed_sha256": "0" * 64}, self.report)
        self.assertEqual(result["classification"], "UNCLASSIFIED_REDACTED")

    def test_untyped_length_refused(self):
        result = module.classify_fingerprint({"observed_bytes": "1532", "observed_sha256": module.EXPECTED_SHA}, self.report)
        self.assertEqual(result["classification"], "UNCLASSIFIED_REDACTED")

    def test_new_observer_message_is_not_old_trace(self):
        result = module.classify_fingerprint({"observed_bytes": 28, "observed_sha256": "fb017b1ae9cf0bb2aa77d824874a11be175f3816d6eb117d8de707c0a66014f1"}, self.report)
        self.assertEqual(result["classification"], "UNCLASSIFIED_REDACTED")

    def test_extra_dynamic_input_never_exported(self):
        result = module.classify_fingerprint({"observed_bytes": 1532, "observed_sha256": module.EXPECTED_SHA,
                                             "secret": "SYNTHETIC_SECRET"}, self.report)
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))

    def test_current_observation_does_not_change_old_match(self):
        self.assertEqual(len(self.report["exact_matches"]), 1)
        self.assertEqual(self.report["exact_matches"][0]["public_candidate"], "durable_not_converged_idle")

if __name__ == "__main__":
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    report = {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "python": sys.version, "output": stream.getvalue(), "production_calls": 0}
    with (HERE / "TEST_RESULTS.json").open("x") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
