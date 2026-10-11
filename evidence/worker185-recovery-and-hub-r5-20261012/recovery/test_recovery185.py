"""Offline recovery-controller tests; real frozen loader/command, synthetic child."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TRANSPORT = HERE.parent.parent
ORIGINAL = TRANSPORT / "bound-r1/caller-static/actual-bound-r1"
spec = importlib.util.spec_from_file_location("recovery185", HERE / "recover_dryrun185_once.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Checks(unittest.TestCase):
    def setUp(self):
        (HERE / "scratch").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=HERE / "scratch")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / "preintent-recovery-r1"
        self.dest = self.base / "runlogs/dryrun-recovery-1"
        self.home.mkdir()
        (self.base / "runlogs/dryrun-1").mkdir(parents=True)
        for name in (*m.PINS, "collect_preflight185.py"):
            target = self.base / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ORIGINAL / name).read_bytes())
        packet = json.loads((TRANSPORT / "MAIN_CALLER_STAGE_PACKET.json").read_bytes())
        row = next(row for row in packet if row["name"] == "preflight/REVIEW.json")
        (self.base / "preflight/REVIEW.json").write_bytes(base64.b64decode(row["base64"], validate=True))
        self.assertEqual(m.SHA((self.base / "preflight/REVIEW.json").read_bytes()), m.OLD_REVIEW)
        record = json.loads(json.loads((TRANSPORT / "MAIN_DRYRUN_RETURN_READONLY.json").read_bytes())["stdout"])["record"]
        (self.base / "runlogs/dryrun-1/RETURN.json").write_bytes(m.encode(record))
        (self.base / "runlogs/dryrun-1/stdout").write_bytes(b"")
        self.assertEqual(m.SHA(m.encode(record)), m.OLD_RETURN)
        for name in ("recover_dryrun185_once.py", *m.MATERIALS):
            (self.home / name).write_bytes((HERE / name).read_bytes())
        for key, value in (("BASE", self.base), ("HOME", self.home), ("DEST", self.dest)):
            patcher = patch.object(m, key, value)
            patcher.start(); self.addCleanup(patcher.stop)
        patcher = patch.object(m, "trusted_directory", return_value=None)
        patcher.start(); self.addCleanup(patcher.stop)
        self.review = {"verdict": m.VERDICT, "reviewer_thread_id": m.REVIEWER, "blocking_findings": [],
            "phase": "dryrun", "task_id": m.TASK, "generation": m.GENERATION,
            "original_review_sha256": m.OLD_REVIEW, "old_return_sha256": m.OLD_RETURN,
            "trace_sha256": m.TRACE, "classification_sha256": m.CLASSIFICATION,
            "classification_review_sha256": m.CLASS_REVIEW, "recovery_path": str(self.dest),
            "files": {name: m.SHA((self.home / name).read_bytes()) for name in ("recover_dryrun185_once.py", *m.MATERIALS)},
            **{key: False for key in m.FALSE_SCOPE}}
        self.write_review()
        self.runner = m.load_runner()
        self.real_run = self.runner.run
        self.runner.run = self.fake_run
        patcher = patch.object(m, "load_runner", return_value=self.runner)
        patcher.start(); self.addCleanup(patcher.stop)
        self.calls = []
        self.outcome = "known"

    def write_review(self):
        raw = m.encode(self.review)
        (self.home / "RECOVERY_REVIEW.json").write_bytes(raw)
        self.review_sha = m.SHA(raw)

    def fake_run(self, argv, destination, deadline):
        self.assertTrue((self.home / "RECOVERY_INTENT.json").exists())
        self.assertEqual(deadline, 180)
        self.assertEqual(argv[-4:], ["--mode", "dryrun", "--review-sha256", m.OLD_REVIEW])
        self.calls.append(argv)
        destination.mkdir()
        self.runner.exclusive(destination / "LAUNCH_INTENT.json", {"fixture_only": True, "argv": argv})
        record = {"state": "UNKNOWN_RECONCILE_NO_RETRY", "returncode": 1, "error_type": None,
            "failure_code": None, "owned_child_exit_proven": True,
            "stderr": {"observed_bytes": 1532, "observed_sha256": m.TRACE},
            "stdout": {"observed_bytes": 0, "observed_sha256": m.SHA(b"")},
            "stored_stdout_sha256": m.SHA(b""), "automatic_retry": False}
        stdout = b""
        if self.outcome in ("success", "success-wrong-commit"):
            intent = {"mode": "dryrun", "task_id": m.TASK, "review_sha256": m.OLD_REVIEW,
                "worker": {"generation": m.GENERATION}, "input_sha256": m.PINS["preflight/INPUT.json"]}
            self.runner.exclusive(self.base / "preflight/dryrun.intent.json", intent)
            result = {"state": "RETURNED_CONFIRMED", "returncode": 0, "mode": "dryrun",
                "task_id": m.TASK, "review_sha256": m.OLD_REVIEW, "commit_seq": None,
                "intent_sha256": m.SHA(m.encode(intent))}
            if self.outcome == "success-wrong-commit":
                result["commit_seq"] = 7511
            self.runner.exclusive(self.base / "preflight/dryrun.result.json", result)
            stdout = m.encode(result)
            record.update(state="CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION", returncode=0,
                stdout={"observed_bytes": len(stdout), "observed_sha256": m.SHA(stdout)},
                stored_stdout_sha256=m.SHA(stdout), stderr={"observed_bytes": 0, "observed_sha256": m.SHA(b"")})
        elif self.outcome == "unknown":
            secret = b"synthetic confidential error"
            record["stderr"] = {"observed_bytes": len(secret), "observed_sha256": m.SHA(secret)}
        elif self.outcome == "timeout":
            record.update(error_type="ValueError", failure_code="LOCAL_RUNNER_BOUNDED_FAILURE")
        (destination / "stdout").write_bytes(stdout)
        self.runner.exclusive(destination / "RETURN.json", record)
        return record

    def refused_without_child(self):
        result = m.recover(self.review_sha)
        self.assertEqual(self.calls, [])
        self.assertFalse((self.home / "RECOVERY_INTENT.json").exists())
        self.assertFalse(result["bounded_run_invoked"])
        return result

    def test_01_known_refusal_consumes_once_preserves_old(self):
        old = (self.base / "runlogs/dryrun-1/RETURN.json").read_bytes()
        result = m.recover(self.review_sha)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["state"], "CONFIRMED_PREINTENT_REFUSAL_RECOVERY_CONSUMED")
        self.assertEqual(result["diagnostic"]["fixed_code"], "durable_not_converged_idle")
        self.assertEqual((self.base / "runlogs/dryrun-1/RETURN.json").read_bytes(), old)
        m.recover(self.review_sha)
        self.assertEqual(len(self.calls), 1)

    def test_02_success_has_no_ingest(self):
        self.outcome = "success"
        result = m.recover(self.review_sha)
        self.assertEqual(result["state"], "DRYRUN_RETURNED_CONFIRMED_NO_INGEST_AUTHORIZATION")
        self.assertFalse(result["ingest_authorized"])
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((self.base / "preflight/ingest.intent.json").exists())

    def test_03_unknown_stderr_only_hash(self):
        self.outcome = "unknown"
        result = m.recover(self.review_sha)
        self.assertEqual(result["state"], "UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(result["diagnostic"]["classification"], "UNKNOWN_HASH_RETAINED")
        self.assertNotIn("synthetic confidential", json.dumps(result))

    def test_04_timeout_does_not_use_matching_partial_hash(self):
        self.outcome = "timeout"
        result = m.recover(self.review_sha)
        self.assertEqual(result["diagnostic"]["classification"], "UNKNOWN_HASH_RETAINED")

    def test_05_wrong_old_return_refused(self):
        with (self.base / "runlogs/dryrun-1/RETURN.json").open("ab") as file:
            file.write(b" ")
        self.refused_without_child()

    def test_06_wrong_trace_refused(self):
        (self.home / "OLD_FAILURE_TRACE.txt").write_bytes(b"wrong")
        self.refused_without_child()

    def test_07_wrong_classification_review_refused(self):
        (self.home / "CLASSIFICATION_REVIEW.json").write_bytes(b"{}")
        self.refused_without_child()

    def test_08_wrong_original_review_refused(self):
        (self.base / "preflight/REVIEW.json").write_bytes(b"{}")
        self.refused_without_child()

    def test_09_wrong_task_review_refused(self):
        self.review["task_id"] = "another-task"
        self.write_review(); self.refused_without_child()

    def test_10_wrong_generation_review_refused(self):
        self.review["generation"] = "0" * 32
        self.write_review(); self.refused_without_child()

    def test_11_ingest_phase_refused(self):
        self.review["phase"] = "ingest"
        self.write_review(); self.refused_without_child()

    def test_12_any_expanded_authority_refused(self):
        for key in m.FALSE_SCOPE:
            self.review[key] = True; self.write_review()
            self.refused_without_child()
            self.review[key] = False

    def test_13_business_artifact_refused(self):
        (self.base / "preflight/dryrun.intent.json").write_bytes(b"{}")
        self.refused_without_child()

    def test_14_consumed_destination_refused(self):
        self.dest.mkdir()
        self.refused_without_child()

    def test_15_wrong_caller_bytes_refused(self):
        with (self.base / "preflight185_once.py").open("ab") as file:
            file.write(b"\n")
        self.refused_without_child()

    def test_16_wrong_input_refused(self):
        (self.base / "preflight/INPUT.json").write_bytes(b"{}")
        self.refused_without_child()

    def test_17_wrong_controller_review_pin_refused(self):
        self.review["files"]["recover_dryrun185_once.py"] = "0" * 64
        self.write_review(); self.refused_without_child()

    def test_18_create_only_intent_race_no_child(self):
        original_exclusive = m.exclusive
        def racing(path, value):
            if path.name == "RECOVERY_INTENT.json":
                path.write_bytes(b"other-attempt")
            original_exclusive(path, value)
        with patch.object(m, "exclusive", racing):
            result = m.recover(self.review_sha)
        self.assertEqual(self.calls, [])
        self.assertFalse(result["bounded_run_invoked"])
        self.assertEqual((self.home / "RECOVERY_INTENT.json").read_bytes(), b"other-attempt")

    def test_19_failed_intent_fsync_no_child_and_repeat_blocked(self):
        with patch.object(m.os, "fsync", side_effect=OSError("fixture fsync failure")):
            m.recover(self.review_sha)
        self.assertEqual(self.calls, [])
        self.assertTrue((self.home / "RECOVERY_INTENT.json").exists())
        m.recover(self.review_sha)
        self.assertEqual(self.calls, [])

    def test_20_finalizer_failure_unknown_no_retry(self):
        original_exclusive = m.exclusive
        def fail_result(path, value):
            if path.name == "RECOVERY_RESULT.json":
                raise OSError("synthetic confidential filesystem error")
            return original_exclusive(path, value)
        with patch.object(m, "exclusive", fail_result):
            result = m.recover(self.review_sha)
        self.assertEqual(result["state"], "UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(result["controller_failure"]["stage"], "RECOVERY_RESULT_CREATE")
        self.assertNotIn("confidential", json.dumps(result))
        m.recover(self.review_sha)
        self.assertEqual(len(self.calls), 1)

    def test_21_symlink_material_refused(self):
        file = self.home / "OLD_FAILURE_TRACE.txt"
        file.unlink(); file.symlink_to(HERE / "OLD_FAILURE_TRACE.txt")
        self.refused_without_child()

    def test_22_real_original_bounded_run_synthetic_only(self):
        destination = self.base / "runlogs/synthetic-only"
        record = self.real_run([sys.executable, "-I", "-S", "-B", "-c",
            "import sys;sys.stderr.write('fixed-fixture-error');sys.exit(1)"], destination, deadline=30)
        index = 1
        while (HERE / f"SYNTHETIC_RUNNER_{index:02d}.json").exists():
            index += 1
        with (HERE / f"SYNTHETIC_RUNNER_{index:02d}.json").open("x") as file:
            json.dump(record, file, indent=2); file.write("\n")
        self.assertTrue(record["owned_child_exit_proven"])
        self.assertEqual(record["returncode"], 1)
        self.assertEqual(record["stderr"]["observed_sha256"], hashlib.sha256(b"fixed-fixture-error").hexdigest())
        self.assertFalse((destination / "stderr").exists())

    def test_23_original_source_bytes_unchanged(self):
        for name, digest in m.PINS.items():
            self.assertEqual(m.SHA((ORIGINAL / name).read_bytes()), digest)

    def test_24_success_with_commit_is_not_dryrun_confirmation(self):
        self.outcome = "success-wrong-commit"
        result = m.recover(self.review_sha)
        self.assertEqual(result["state"], "UNKNOWN_RECONCILE_NO_RETRY")
        self.assertEqual(result["controller_failure"]["stage"], "ORIGINAL_DRYRUN_CONFIRMATION")
        self.assertEqual(len(self.calls), 1)

    def test_25_hardlinked_material_refused(self):
        source = self.home / "OLD_FAILURE_TRACE.txt"
        os.link(source, self.home / "duplicate")
        self.refused_without_child()

    def test_26_unproven_exit_never_gets_known_classification(self):
        registry = json.loads((HERE / "PUBLIC_ERROR_FINGERPRINTS.json").read_bytes())
        record = {"returncode": 1, "owned_child_exit_proven": False, "error_type": None,
            "failure_code": None, "stdout": {"observed_bytes": 0},
            "stderr": {"observed_bytes": 1532, "observed_sha256": m.TRACE}}
        self.assertEqual(m.diagnostic(record, registry)["classification"], "UNKNOWN_HASH_RETAINED")

if __name__ == "__main__":
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    report = {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "python": sys.version, "executable": sys.executable, "source_sha256": m.SHA((HERE / "recover_dryrun185_once.py").read_bytes()),
        "output": output.getvalue(), "production_calls": 0, "real_business_child_calls": 0}
    index = 1
    while (HERE / f"TEST_RESULTS_{index:02d}.json").exists():
        index += 1
    with (HERE / f"TEST_RESULTS_{index:02d}.json").open("x") as file:
        json.dump(report, file, indent=2); file.write("\n")
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
