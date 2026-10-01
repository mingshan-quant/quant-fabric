"""Bounded synthetic receiver review. Writes only routing-owned scratch/reports.

Uses Main's real staged core CLI only after execution-binding support exists.
No network, production dispatch, market input, model call or formal acceptance.
Failing assertions are counterexamples for Main, not production changes.
"""
import copy
from datetime import datetime, timezone
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
N = HERE.parent
SCRATCH = HERE / "test-runtime"
SCRATCH.mkdir(exist_ok=True)
tempfile.tempdir = str(SCRATCH)
sys.dont_write_bytecode = True
sys.path.insert(0, str(N / "worker"))

CORE = N / "paired/qf_paired_calibration.py"
assert 'parser.add_argument("--execution-binding-sha256", required=True)' in CORE.read_text(), \
    "WAIT_FOR_MAIN_CORE_CLI_ARGUMENT"
WATCHED = [N / "worker/qf_paired_worker.py", N / "worker/test_paired_worker.py", CORE,
           N / "paired/test_paired_calibration.py"]


def identities():
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in WATCHED}


BEFORE = identities()
base = importlib.import_module("test_paired_worker")
W = base.W
OBSERVATIONS = []


class Supplemental(base.WorkerTests):
    def note(self, **values):
        OBSERVATIONS.append({"test": self._testMethodName, **values})

    def directory(self):
        return next(self.root.rglob("binding.json")).parent

    def original(self):
        result = self.execute()
        self.assertEqual(result["status"], "success", result.get("summary"))
        directory = self.directory()
        binding = W.parse((directory / "binding.json").read_bytes())
        return result, directory, binding

    def rewrite_report(self, directory, mutate):
        path = directory / "engine-output.json"
        report = W.parse(path.read_bytes())
        mutate(report)
        raw = W.canonical_bytes(report["result"])
        report.update(result_sha256=W.sha(raw), result_bytes=len(raw))
        path.write_bytes(W.canonical_bytes(report))

    def assert_verify_refused(self, directory, binding):
        try:
            W.verify_output(directory, binding)
        except (W.ExecutionError, ValueError, KeyError, TypeError, OSError):
            return
        self.fail("mutated original accepted by verify_output")

    def test_s01_same_allocation_other_task_and_budget_identity_no_spawn(self):
        self.original()
        self.task["task_id"] = self.worker.config["current_task"] = "synthetic-other"
        self.worker._current_claim_context["task_id"] = "synthetic-other"
        self.task["claim_id"] = self.worker._current_claim_context["claim_id"] = "new-claim"
        self.task["params"]["paired_execution_contract"]["allocation_sha256"] = "b" * 64
        self.task["params"]["paired_execution_contract"]["reopen_sha256"] = "c" * 64
        self.assertEqual(self.execute()["summary"], "allocation_already_bound_to_another_execution")
        self.assertEqual((self.engine_calls, self.download_calls), (1, 1))

    def test_s02_cross_allocation_original_and_marker_copy_refused(self):
        _, directory, binding = self.original()
        other = directory.parent / "synthetic-other-custody"
        other.mkdir()
        changed = copy.deepcopy(binding)
        changed["contract"]["allocation_id"] = "other-allocation"
        for name in ("input.json", "pins.json", "engine-output.json", "engine-output.json.computing"):
            (other / name).write_bytes((directory / name).read_bytes())
        (other / "started.json").write_bytes(W.canonical_bytes({
            "binding_sha256": W.sha(W.canonical_bytes(changed)), "execution_attempt": 1}))
        self.assert_verify_refused(other, changed)

    def test_s03_every_pin_mutation_refused(self):
        _, directory, binding = self.original()
        for key in binding["input"]["pins"]:
            with self.subTest(pin=key):
                changed = copy.deepcopy(binding)
                changed["input"]["pins"][key] = "f" * 64 if key.endswith("sha256") else "synthetic-wrong"
                self.assert_verify_refused(directory, changed)

    def test_s04_result_cashflow_body_removed_and_rehashed_must_fail(self):
        _, directory, binding = self.original()

        def strip(report):
            for case in report["result"]["cases"].values():
                case.pop("arm_totals")
                case.pop("second_minus_first_net")
                for event in case["events"]:
                    event.pop("second_minus_first_net")
                    event["arms"] = {arm: None for arm in event["arms"]}
        self.rewrite_report(directory, strip)
        try:
            W.verify_output(directory, binding)
        except (W.ExecutionError, ValueError, KeyError, TypeError, OSError) as exc:
            self.note(rejected=type(exc).__name__)
            return
        for name in ("evidence.json", "delivery.json"):
            (directory / name).unlink()
        recovered = self.execute()
        self.note(accepted=True, arm_payload=None, arm_totals_missing=True,
                  original_execution_binding_unchanged=True, self_digest_recomputed=True,
                  recovery_status=recovered["status"], engine_calls=self.engine_calls)
        self.fail("missing cashflow bodies and null arms accepted with matching self-digest")

    def test_s05_result_event_timestamp_mutation_must_fail(self):
        _, directory, binding = self.original()

        def shift(report):
            report["result"]["cases"]["base"]["events"][0]["event_timestamp_ms"] += 10**12
        self.rewrite_report(directory, shift)
        self.assert_verify_refused(directory, binding)

    def test_s06_all_marker_and_reservation_bindings_refused(self):
        _, directory, binding = self.original()
        for name, keys in {
            "engine-output.json.computing": ["input_sha256", "pins_sha256", "started_at", "execution_binding_sha256"],
            "started.json": ["binding_sha256", "execution_attempt"],
        }.items():
            path = directory / name
            raw = path.read_bytes()
            for key in keys:
                with self.subTest(file=name, field=key):
                    record = W.parse(raw)
                    record[key] = 2 if key == "execution_attempt" else "wrong"
                    path.write_bytes(W.canonical_bytes(record))
                    try:
                        self.assert_verify_refused(directory, binding)
                    finally:
                        path.write_bytes(raw)

    def test_s07_metering_nan_negative_and_excess_refused(self):
        _, directory, binding = self.original()
        path = directory / "engine-output.json"
        original = path.read_bytes()
        for key in ("cpu_seconds", "wall_seconds"):
            for value in ("nan", "inf", -1, 61, True):
                with self.subTest(field=key, value=value):
                    report = W.parse(original)
                    report["metering"][key] = value
                    path.write_bytes(W.canonical_bytes(report))
                    self.assert_verify_refused(directory, binding)
        path.write_bytes(original)

    def test_s08_torn_evidence_without_delivery_recovers_without_execution(self):
        _, directory, binding = self.original()
        original_hash = W.sha((directory / "engine-output.json").read_bytes())
        (directory / "delivery.json").unlink()
        (directory / "evidence.json").write_bytes(b"{")
        result = self.execute()
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.engine_calls, 1)
        archive = directory / ("evidence.json.quarantine-" + W.sha(b"{"))
        self.assertEqual(archive.read_bytes(), b"{")
        self.assertEqual(W.sha((directory / "engine-output.json").read_bytes()), original_hash)

    def test_s09_torn_evidence_with_valid_delivery_recovers_without_execution(self):
        result, directory, _ = self.original()
        delivery = (directory / "delivery.json").read_bytes()
        (directory / "evidence.json").write_bytes(b"{")
        try:
            recovered = self.execute()
        except W.ExecutionError as exc:
            self.note(error=str(exc), engine_calls=self.engine_calls,
                      original_delivery_unchanged=(directory / "delivery.json").read_bytes() == delivery,
                      original_output_present=(directory / "engine-output.json").is_file())
            self.fail("valid original and delivery blocked after derived rebuild: " + str(exc))
        self.assertEqual(recovered["status"], "success")
        self.assertEqual(recovered["evidence_id"], result["evidence_id"])
        self.assertEqual(self.engine_calls, 1)

    def test_s10_torn_delivery_localdup_reconciles_actual_receipt(self):
        original, directory, _ = self.original()
        (directory / "delivery.json").write_bytes(b"{")
        direct = self.worker._upload_evidence_once
        self.worker.upload_evidence = lambda *a: {"status": "skipped_duplicate", "evidence_id": "duplicate_local"}
        calls = []

        def reconcile(*args):
            calls.append(args[0])
            return direct(*args)
        self.worker._upload_evidence_once = reconcile
        recovered = self.execute()
        self.assertEqual(recovered["evidence_id"], original["evidence_id"])
        self.assertEqual(calls, [self.task["task_id"]])
        self.assertEqual(self.engine_calls, 1)
        self.assertEqual(next(directory.glob("delivery.json.quarantine-*")).read_bytes(), b"{")

    def test_s11_torn_derived_invalid_original_not_quarantined(self):
        _, directory, binding = self.original()
        (directory / "evidence.json").write_bytes(b"{")
        (directory / "engine-output.json").write_bytes(b"{}")
        with self.assertRaises((W.ExecutionError, ValueError, KeyError)):
            with W.allocation_lock(directory):
                W.derived_record(directory / "evidence.json", binding)
        self.assertEqual((directory / "evidence.json").read_bytes(), b"{")
        self.assertFalse(list(directory.glob("*.quarantine-*")))
        self.assertEqual(self.engine_calls, 1)

    def test_s12_parseable_conflict_and_duplicate_keys_never_quarantined(self):
        _, directory, binding = self.original()
        path = directory / "evidence.json"
        for raw in (b'{"task_id":"different"}', b'{"x":1,"x":2}'):
            path.write_bytes(raw)
            with self.assertRaises((W.ExecutionError, ValueError)):
                self.execute()
            self.assertEqual(path.read_bytes(), raw)
            self.assertFalse(list(directory.glob("*.quarantine-*")))
        self.assertEqual(self.engine_calls, 1)

    def test_s13_quarantine_collision_preserves_both(self):
        _, directory, binding = self.original()
        path = directory / "evidence.json"
        path.write_bytes(b"{")
        archive = path.with_name(path.name + ".quarantine-" + W.sha(b"{"))
        archive.write_bytes(b"existing-different")
        with self.assertRaises(W.ExecutionError):
            with W.allocation_lock(directory):
                W.derived_record(path, binding)
        self.assertEqual(path.read_bytes(), b"{")
        self.assertEqual(archive.read_bytes(), b"existing-different")

    def test_s14_immutable_fsync_failure_never_exposes_final(self):
        path = self.root / "synthetic.json"
        with patch.object(W.os, "fsync", side_effect=OSError("injected fsync failure")):
            with self.assertRaises(OSError):
                W.immutable(path, {"synthetic": True})
        self.assertFalse(path.exists())
        self.assertFalse(list(self.root.glob("synthetic.json.partial-*")))

    def test_s15_immutable_hardlink_unsupported_no_replace_fallback(self):
        path = self.root / "synthetic.json"
        with patch.object(W.os, "link", side_effect=OSError("hardlinks unavailable")):
            with self.assertRaises(OSError):
                W.immutable(path, {"synthetic": True})
        self.assertFalse(path.exists())

    def test_s16_quarantine_interrupted_after_correction_before_unlink_replays(self):
        _, directory, binding = self.original()
        path = directory / "evidence.json"
        path.write_bytes(b"{")
        unlink = Path.unlink

        def fail_final(candidate, *args, **kwargs):
            if candidate == path:
                raise OSError("synthetic crash before final unlink")
            return unlink(candidate, *args, **kwargs)
        with patch.object(Path, "unlink", fail_final):
            with self.assertRaises(OSError):
                with W.allocation_lock(directory):
                    W.derived_record(path, binding)
        self.assertEqual(path.read_bytes(), b"{")
        with W.allocation_lock(directory):
            self.assertIsNone(W.derived_record(path, binding))
        self.assertFalse(path.exists())
        self.assertEqual(len(list(directory.glob("evidence.json.quarantine-*"))), 1)

    @unittest.skipUnless(os.name == "posix", "native POSIX lock check only")
    def test_s17_second_process_allocation_lock_refused(self):
        directory = self.root / "lock-fixture"
        directory.mkdir()
        probe = "import fcntl,sys; f=open(sys.argv[1],'a+b'); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)"
        with W.allocation_lock(directory):
            outcome = subprocess.run([sys.executable, "-B", "-c", probe, str(directory / ".custody.lock")],
                                     capture_output=True, timeout=5)
            self.assertNotEqual(outcome.returncode, 0)
            self.assertIn(b"BlockingIOError", outcome.stderr)
        outcome = subprocess.run([sys.executable, "-B", "-c", probe, str(directory / ".custody.lock")],
                                 capture_output=True, timeout=5)
        self.assertEqual(outcome.returncode, 0)

    def test_s18_upload_receipt_mismatches_never_cached(self):
        self.upload_response = {"status": "error"}
        _, directory, binding = self._partial_original()
        raw = (directory / "evidence.json").read_bytes()
        good = {"status": "stored", "file_id": "synthetic-evidence",
                "content_sha256": W.sha(raw), "size_bytes": len(raw)}
        for field, value in (("status", "error"), ("file_id", "duplicate_local"),
                             ("content_sha256", "f" * 64), ("size_bytes", len(raw) + 1),
                             ("size_bytes", str(len(raw)))):
            with self.subTest(field=field, value=value):
                receipt = dict(good, **{field: value})
                self.worker.upload_evidence = lambda *args, r=receipt: r
                self.assertEqual(self.execute()["status"], "partial")
                self.assertFalse((directory / "delivery.json").exists())
        self.assertEqual(self.engine_calls, 1)

    def _partial_original(self):
        result = self.execute()
        self.assertEqual(result["status"], "partial")
        directory = self.directory()
        return result, directory, W.parse((directory / "binding.json").read_bytes())

    def test_s19_cached_outer_evidence_id_must_match_confirmed_upload(self):
        _, directory, _ = self.original()
        path = directory / "delivery.json"
        receipt = W.parse(path.read_bytes())
        receipt["evidence_id"] = "different-unrelated-evidence"
        path.write_bytes(W.canonical_bytes(receipt))
        try:
            result = self.execute()
        except W.ExecutionError:
            return
        self.note(returned_evidence_id=result["evidence_id"],
                  confirmed_upload_id=result["upload"]["file_id"], status=result["status"])
        self.fail("cache returned success with outer evidence_id different from confirmed receipt")

    def test_s20_cached_outer_path_node_count_must_match_envelope(self):
        _, directory, _ = self.original()
        path = directory / "delivery.json"
        original = path.read_bytes()
        for key, value in (("node_id", "local-OTHER"), ("evidence_count", 999),
                           ("evidence_file", str(self.root / "unrelated.json"))):
            with self.subTest(field=key):
                receipt = W.parse(original)
                receipt[key] = value
                path.write_bytes(W.canonical_bytes(receipt))
                try:
                    result = self.execute()
                except W.ExecutionError:
                    continue
                self.note(field=key, returned=result[key], status=result["status"])
                self.fail("cached outer delivery identity accepted: " + key)

    def test_s21_post_spawn_wait_error_keeps_actual_spawn_identity(self):
        real_popen = W.subprocess.Popen
        pids = []

        class RealSpawnThenWaitError:
            def __init__(instance, command, **kwargs):
                # Harmless process; no engine execution or market calculation.
                instance.child = real_popen([sys.executable, "-B", "-c", "pass"], **kwargs)
                instance.pid = instance.child.pid
                pids.append(instance.pid)

            def __enter__(instance):
                return instance

            def __exit__(instance, *args):
                instance.child.wait(timeout=5)
                instance.child.__exit__(*args)

            def wait(instance, timeout=None):
                raise OSError("synthetic post-spawn wait error")

            def kill(instance):
                return instance.child.kill()

        with patch.object(W.subprocess, "Popen", RealSpawnThenWaitError):
            result = W.execute(self.worker, self.task)
        self.note(real_harmless_child_pid=pids[0], child_reaped=True,
                  engine_started=result["details"]["engine_started"],
                  execution_attempts=result["details"]["metering"]["execution_attempts"])
        self.assertTrue(result["details"]["engine_started"], "Popen succeeded but execution is reported absent")
        self.assertEqual(result["details"]["process_id"], pids[0])

    def test_s22_real_timeout_kills_and_reaps_child(self):
        processes = []
        real_popen = W.subprocess.Popen

        def observe(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            processes.append(child)
            return child
        with (self.root / "timeout.out").open("wb") as out, (self.root / "timeout.err").open("wb") as err:
            with patch.object(W.subprocess, "Popen", observe):
                with self.assertRaises(subprocess.TimeoutExpired) as raised:
                    W.process_once([sys.executable, "-B", "-c", "import time; time.sleep(10)"],
                                   timeout=0.05, stdout=out, stderr=err)
        self.assertEqual(raised.exception.started_pid, processes[0].pid)
        self.assertIsNotNone(processes[0].poll())
        self.assertEqual(processes[0].wait(timeout=0.1), processes[0].returncode)

    def test_s23_receipt_transport_error_does_not_rewrite_persisted_recovery(self):
        _, directory, _ = self.original()
        for name in ("evidence.json", "delivery.json"):
            (directory / name).unlink()
        self.worker.upload_evidence = lambda *args: (_ for _ in ()).throw(OSError("synthetic transport unavailable"))
        try:
            outcome = self.execute()
        except W.ExecutionError as exc:
            self.note(error=str(exc), original_evidence_persisted=(directory / "evidence.json").is_file(),
                      engine_calls=self.engine_calls)
            self.fail("transport error became immutable custody error after recovery: " + str(exc))
        except OSError as exc:
            self.assertEqual(str(exc), "synthetic transport unavailable")
        else:
            self.assertEqual(outcome["status"], "partial")
        preserved = (directory / "evidence.json").read_bytes()
        self.worker.upload_evidence = self.upload
        self.assertEqual(self.execute()["status"], "success")
        self.assertEqual((directory / "evidence.json").read_bytes(), preserved)
        self.assertEqual(self.engine_calls, 1)


if __name__ == "__main__":
    report_path = HERE / (sys.argv[1] if len(sys.argv) > 1 else "worker-second-review-tests.json")
    assert report_path.parent.resolve() == HERE, "report must stay in routing"
    loader = unittest.TestLoader()
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(base.WorkerTests)])
    for name in sorted(Supplemental.__dict__):
        if name.startswith("test_s") and name[6:8].isdigit():
            suite.addTest(Supplemental(name))
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    after = identities()
    report = {"scope": "LOCAL_SYNTHETIC_ENGINEERING_REVIEW_NOT_FORMAL_ACCEPTANCE",
              "generated_at": datetime.now(timezone.utc).isoformat(),
              "source_before": BEFORE, "source_after": after, "sources_stable": BEFORE == after,
              "fixture_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "skips": len(result.skipped), "observations": OBSERVATIONS,
              "network_requests": 0, "production_writes": 0, "model_calls": 0,
              "economic_dispatches": 0, "raw_output": stream.getvalue()}
    with report_path.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write("\n")
    print(stream.getvalue())
    print(json.dumps({k: report[k] for k in ("tests_run", "failures", "errors", "sources_stable")}))
    sys.exit(0 if result.wasSuccessful() and BEFORE == after else 1)
