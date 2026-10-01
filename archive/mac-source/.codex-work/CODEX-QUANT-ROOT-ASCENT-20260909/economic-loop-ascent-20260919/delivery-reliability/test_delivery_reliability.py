"""Offline production-code regressions. No transport/model/acceptor is invoked."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
SOURCE = Path(os.environ.get("DELIVERY_TEST_SOURCE", str(BASE / "candidate/10_scripts"))).resolve()
DISPATCH_SOURCE = BASE / "evidence/initial/10_scripts/canonical_delivery_notification_dispatch.py"
ROOT_HASH = "a" * 64
TEST_KEY = "offline-test-only-not-a-production-secret-" * 2
RUNS = BASE / ".test-runs"
RUNS.mkdir(exist_ok=True)
TRACES = {}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=RUNS)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {
            "QF_ROOT": str(self.root), "QF_HUB_ACCEPTANCE_SIGNING_KEY": TEST_KEY,
            "QUANT_FABRIC_DELIVERY_NOTIFICATION_TARGET": "offline:no-network"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.sent = []
        self.transport = subprocess.CompletedProcess([], 0, '{"success":true}', "")
        self.restart()
        self.reg.refresh(initialize_registry=True)

    def restart(self):
        # Only active-root lookup is stubbed; registry, fsync, locks and HMAC
        # validation run unchanged against per-test files in the sidecar.
        stub = types.ModuleType("active_root_contract")
        stub.load_active_root = lambda root: {"sha256": ROOT_HASH}
        with patch.dict(sys.modules, {"active_root_contract": stub}):
            self.reg = load("canonical_delivery_registry", SOURCE / "canonical_delivery_registry.py")
        sys.modules["canonical_delivery_registry"] = self.reg
        old_path = list(sys.path)
        try:
            self.dispatch = load("offline_dispatch", DISPATCH_SOURCE)
        finally:
            sys.path[:] = old_path
        for name, value in {
            "ROOT": self.root, "LEDGERS": self.reg.LEDGERS,
            "REPORTS": self.reg.REPORTS,
            "LOCK": self.reg.LEDGERS / ".dispatch.lock",
            "RECEIPTS": self.reg.LEDGERS / "notification_receipts.jsonl",
            "REPORT": self.reg.REPORTS / "notification_latest.json",
            "HERMES": self.root / "NEVER_EXECUTE_HERMES",
            "HERMES_HOME": self.root / "hermes-test-home",
        }.items():
            setattr(self.dispatch, name, value)

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, sort_keys=True) + "\n")
        return path

    def manifest(self, name="delivery", role="CURRENT_FROZEN_DELIVERY", **extra):
        return self.put(self.reg.REPORTS / (name + "_manifest.json"), {
            "delivery_id": name, "registry_role": role,
            "active_root_sha256": ROOT_HASH, "immutable_delivery_manifest": True,
            **extra})

    def acceptance(self, manifest, *, reject=False):
        identity = self.reg.manifest_identity(manifest)
        value = {
            **identity, "schema_version": self.reg.ACCEPTANCE_SCHEMA_VERSION,
            "decision": "ACCEPTED", "reviewed_by": "cloud-hub-01 / Hermes",
            "reviewed_at": "2026-09-19T00:00:00+00:00",
            "signature_algorithm": "HMAC-SHA256",
        }
        for layer in ("p0", "p1", "p2"):
            path = self.put(self.reg.ACCEPTANCE_SNAPSHOT_DIR / (layer + ".json"), {"offline": layer})
            value[layer + "_snapshot_path"] = str(path)
            value[layer + "_snapshot_sha256"] = self.reg.sha256_file(path)
        if reject:
            value["decision"] = "REJECTED"
        value["signature"] = self.reg.expected_acceptance_signature(value)
        return self.put(self.reg.HUB_ACCEPTANCE_DIR / "acceptance.json", value)

    def ledger(self):
        return self.reg.read_jsonl(self.reg.LEDGER)

    def send(self, *args, **kwargs):
        self.sent.append((args, kwargs))
        if isinstance(self.transport, Exception):
            raise self.transport
        return self.transport

    def run_dispatch(self):
        real_temp = tempfile.NamedTemporaryFile

        def local_temp(*args, **kwargs):
            return real_temp(*args, dir=self.root, **kwargs)

        with patch.object(self.dispatch.subprocess, "run", self.send), \
             patch.object(self.dispatch.tempfile, "NamedTemporaryFile", local_temp), \
             redirect_stdout(io.StringIO()):
            code = self.dispatch.main()
        report = self.reg.read_json(self.dispatch.REPORT)
        TRACES.setdefault(self._testMethodName, []).append({
            "exit_code": code, "send_calls": len(self.sent), "report": report})
        return code, report

    def promote(self):
        manifest = self.manifest(role="HISTORICAL_FROZEN_DELIVERY")
        self.assertEqual(self.reg.refresh()["pending_notification_count"], 0)
        self.manifest(role="CURRENT_FROZEN_DELIVERY")
        state = self.reg.refresh()
        self.assertEqual(state["pending_notifications"][0]["event_type"], "DELIVERY_ROLE_RECLASSIFIED")
        return manifest, state["pending_notifications"][0]["delivery_identity"]

    def test_historical_rejection_can_ack_without_acceptance(self):
        manifest = self.manifest(role="HISTORICAL_FROZEN_DELIVERY")
        acceptance = self.acceptance(manifest, reject=True)
        before = acceptance.read_bytes()
        state = self.reg.refresh()
        self.assertEqual(state["pending_notification_count"], 1)
        identity = state["pending_notifications"][0]["delivery_identity"]
        self.assertTrue(self.reg.acknowledge_notification(identity))
        after = self.reg.refresh()
        self.assertIn(identity, after["notified_delivery_identities"])
        self.assertEqual(after["canonical_accepted_count"], 0)
        self.assertEqual(before, acceptance.read_bytes())

    def test_historical_role_promotion_send_ack_and_restart(self):
        _, identity = self.promote()
        code, report = self.run_dispatch()
        self.assertEqual(code, 0, report)
        self.assertEqual(report["status"], "NOTIFICATION_SENT_AND_ACK_VERIFIED")
        self.assertEqual(report["canonical_accepted_count_after"], 0)
        self.restart()
        code, report = self.run_dispatch()
        self.assertEqual(report["status"], "NO_PENDING_NOTIFICATION")
        self.assertEqual(len(self.sent), 1)
        self.assertIn(identity, self.reg.refresh()["notified_delivery_identities"])

    def test_send_receipt_survives_ack_failure_and_restart(self):
        _, identity = self.promote()
        with patch.object(self.dispatch, "acknowledge_notification", side_effect=OSError("offline crash")):
            code, report = self.run_dispatch()
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "DELIVERY_NOTIFICATION_ACK_FAILED")
        self.assertEqual(len(self.sent), 1)
        self.restart()
        code, report = self.run_dispatch()
        self.assertEqual(code, 0, report)
        self.assertEqual(report["status"], "NOTIFICATION_ACK_RECOVERED_AND_VERIFIED")
        self.assertEqual(report["recovered_delivery_identities"], [identity])
        self.assertEqual(len(self.sent), 1)

    def test_confirmed_receipt_prevents_resend_even_when_ack_keeps_failing(self):
        self.manifest()
        for _ in range(3):
            self.restart()
            with patch.object(self.dispatch, "acknowledge_notification", side_effect=OSError("offline crash")):
                code, report = self.run_dispatch()
            self.assertEqual(code, 1)
            self.assertEqual(report["status"], "DELIVERY_NOTIFICATION_ACK_FAILED")
        self.assertEqual(len(self.sent), 1)

    def test_rejected_unchanged_replay_does_not_grow_ledger_or_renotify(self):
        manifest = self.manifest()
        acceptance = self.acceptance(manifest, reject=True)
        self.reg.refresh()
        self.assertEqual(self.run_dispatch()[0], 0)
        raw = self.reg.LEDGER.read_bytes()
        accepted_bytes = acceptance.read_bytes()
        for _ in range(4):
            self.restart()
            state = self.reg.refresh()
            self.assertEqual(state["changed_this_refresh"], 0)
            self.assertEqual(state["canonical_accepted_count"], 0)
            self.assertEqual(state["pending_notification_count"], 0)
            self.assertEqual(state["acceptance_contract_violation_count"], 1)
            self.assertEqual(self.run_dispatch()[0], 0)
        self.assertEqual(raw, self.reg.LEDGER.read_bytes())
        self.assertEqual(accepted_bytes, acceptance.read_bytes())
        self.assertEqual(len(self.sent), 1)

    def test_historical_rejection_replay_stabilizes_without_mass_ignore(self):
        manifest = self.manifest(role="HISTORICAL_FROZEN_DELIVERY")
        self.acceptance(manifest, reject=True)
        first = self.reg.refresh()
        self.assertEqual(first["acceptance_contract_violation_count"], 1)
        self.reg.refresh()
        raw = self.reg.LEDGER.read_bytes()
        for _ in range(3):
            self.restart()
            state = self.reg.refresh()
            self.assertEqual(state["changed_this_refresh"], 0)
        self.assertEqual(raw, self.reg.LEDGER.read_bytes())
        self.assertEqual(state["canonical_accepted_count"], 0)
        self.assertEqual(state["delivery_count"], 1)

    def test_unchanged_acceptance_recovers_when_missing_snapshot_arrives(self):
        manifest = self.manifest()
        acceptance = self.acceptance(manifest)
        value = self.reg.read_json(acceptance)
        snapshot = Path(value["p2_snapshot_path"])
        raw = snapshot.read_bytes()
        snapshot.unlink()
        before = acceptance.read_bytes()
        state = self.reg.refresh()
        self.assertEqual(state["canonical_accepted_count"], 0)
        self.assertIn("p2_snapshot_missing", state["acceptance_contract_violations"][-1]["acceptance_contract_errors"])
        snapshot.write_bytes(raw)
        self.restart()
        state = self.reg.refresh()
        self.assertEqual(state["canonical_accepted_count"], 1)
        self.assertEqual(state["acceptance_contract_violation_count"], 1)
        self.assertEqual(before, acceptance.read_bytes())

    def test_rejected_acceptance_can_be_corrected(self):
        manifest = self.manifest()
        self.acceptance(manifest, reject=True)
        self.reg.refresh()
        prefix = self.reg.LEDGER.read_bytes()
        self.acceptance(manifest)
        state = self.reg.refresh()
        self.assertTrue(self.reg.LEDGER.read_bytes().startswith(prefix))
        self.assertEqual(state["canonical_accepted_count"], 1)
        self.assertEqual(state["acceptance_contract_violation_count"], 1)

    def test_signed_predecessor_is_not_reapplied_to_new_revision(self):
        manifest = self.manifest()
        acceptance = self.acceptance(manifest)
        self.assertEqual(self.reg.refresh()["canonical_accepted_count"], 1)
        acceptance_bytes = acceptance.read_bytes()
        self.manifest(revision=2)
        self.restart()
        state = self.reg.refresh()
        self.assertEqual(state["canonical_accepted_count"], 0)
        self.assertEqual(state["acceptance_contract_violation_count"], 0)
        self.assertEqual(state["pending_notification_count"], 1)
        self.assertEqual(acceptance_bytes, acceptance.read_bytes())

    def test_manifest_mutation_still_requires_new_notification(self):
        self.manifest()
        self.assertEqual(self.run_dispatch()[0], 0)
        self.manifest(revision=2)
        self.restart()
        self.assertEqual(self.run_dispatch()[0], 0)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.reg.refresh()["canonical_accepted_count"], 0)

    def test_failed_send_never_acks_and_remains_retryable(self):
        self.manifest()
        self.transport = subprocess.CompletedProcess([], 1, '{"success":false}', "")
        code, report = self.run_dispatch()
        self.assertEqual(code, 1)
        self.assertEqual(report["ack_count"], 0)
        self.assertEqual(self.reg.refresh()["notified_delivery_identities"], [])
        self.restart()
        self.transport = subprocess.CompletedProcess([], 0, '{"success":true}', "")
        self.assertEqual(self.run_dispatch()[0], 0)
        self.assertEqual(len(self.sent), 2)

    def test_timeout_never_acks(self):
        self.manifest()
        self.transport = subprocess.TimeoutExpired("offline", 120)
        code, report = self.run_dispatch()
        self.assertEqual(code, 1)
        self.assertEqual(report["send_error_type"], "TimeoutExpired")
        self.assertEqual(self.reg.refresh()["notified_delivery_identities"], [])

    def test_ambiguous_success_never_acks(self):
        self.manifest()
        for stdout in ('{}', '{"success":true,"skipped":true}', 'not-json', '{"success":true,"error":"x"}'):
            with self.subTest(stdout=stdout):
                self.transport = subprocess.CompletedProcess([], 0, stdout, "")
                self.assertEqual(self.run_dispatch()[0], 1)
                self.assertEqual(self.reg.refresh()["notified_delivery_identities"], [])

    def test_receipt_write_failure_does_not_ack(self):
        self.manifest()
        with patch.object(self.dispatch, "append_receipt", side_effect=OSError("offline disk failure")):
            with self.assertRaises(OSError):
                self.run_dispatch()
        self.assertEqual(self.reg.refresh()["notified_delivery_identities"], [])

    def test_crash_after_ack_before_projection_recovers_without_send(self):
        self.manifest()
        real_refresh = self.dispatch.refresh
        calls = []

        def fail_second_refresh():
            calls.append(True)
            if len(calls) == 2:
                raise OSError("offline projection failure")
            return real_refresh()

        with patch.object(self.dispatch, "refresh", fail_second_refresh):
            self.assertEqual(self.run_dispatch()[0], 1)
        self.restart()
        code, report = self.run_dispatch()
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "NO_PENDING_NOTIFICATION")
        self.assertEqual(len(self.sent), 1)

    def test_partial_batch_ack_recovery_is_idempotent(self):
        self.manifest("one")
        self.manifest("two")
        real_ack = self.dispatch.acknowledge_notification
        calls = []

        def fail_second_ack(identity):
            calls.append(identity)
            if len(calls) == 2:
                raise OSError("offline partial ack")
            return real_ack(identity)

        with patch.object(self.dispatch, "acknowledge_notification", fail_second_ack):
            self.assertEqual(self.run_dispatch()[0], 1)
        self.restart()
        self.assertEqual(self.run_dispatch()[0], 0)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.reg.refresh()["notified_delivery_identities"]), 2)

    def test_ack_unknown_identity_still_fails_closed(self):
        for identity in ("f" * 64, "registry", ""):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                self.reg.acknowledge_notification(identity)

    def test_ack_only_row_cannot_establish_identity(self):
        identity = "f" * 64
        self.reg.append_event({"event_type": "DELIVERY_NOTIFICATION_ACK",
                               "delivery_identity": identity, "status": "NOTIFIED"},
                              known_ids=set())
        with self.assertRaisesRegex(ValueError, "unknown_delivery_identity"):
            self.reg.acknowledge_notification(identity)

    def test_rejected_missing_manifest_notification_can_ack(self):
        manifest = self.manifest()
        self.acceptance(manifest)
        manifest.unlink()
        state = self.reg.refresh()
        self.assertEqual(state["pending_notification_count"], 1)
        self.assertEqual(self.run_dispatch()[0], 0)
        self.assertEqual(self.reg.refresh()["canonical_accepted_count"], 0)

    def test_invalid_signature_remains_rejected_after_ack(self):
        manifest = self.manifest()
        acceptance = self.acceptance(manifest)
        payload = self.reg.read_json(acceptance)
        payload["signature"] = "0" * 64
        self.put(acceptance, payload)
        self.assertEqual(self.run_dispatch()[0], 0)
        state = self.reg.refresh()
        self.assertEqual(state["canonical_accepted_count"], 0)
        self.assertIn("signature_mismatch", state["acceptance_contract_violations"][-1]["acceptance_contract_errors"])

    def test_promoted_delivery_stays_acked_after_receipt_evidence_eviction(self):
        self.promote()
        self.dispatch.RECEIPT_READ_ROWS = 2
        outcomes = []
        for _ in range(6):
            code, report = self.run_dispatch()
            outcomes.append(code)
        self.assertEqual(outcomes, [0] * 6)
        self.assertEqual(len(self.sent), 1)
        # Loss of transport dedup evidence does not undo the durable registry ACK.
        self.dispatch.RECEIPTS.rename(self.dispatch.RECEIPTS.with_suffix(".retained"))
        self.restart()
        self.assertEqual(self.run_dispatch()[0], 0)
        self.assertEqual(len(self.sent), 1)

    def test_receipt_tail_is_bounded_not_exactly_once(self):
        self.manifest()
        self.dispatch.RECEIPT_READ_ROWS = 2
        with patch.object(self.dispatch, "acknowledge_notification", side_effect=OSError("permanent failure")):
            for _ in range(5):
                self.assertEqual(self.run_dispatch()[0], 1)
        self.assertGreater(len(self.sent), 1)

    def test_real_process_restart_recovers_confirmed_send(self):
        self.promote()
        results = []
        for mode in ("fail-ack", "normal", "normal"):
            process = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()),
                 "--child", str(self.root), mode],
                env={**os.environ, "DELIVERY_TEST_SOURCE": str(SOURCE)},
                text=True, capture_output=True, check=True, timeout=20)
            results.append(json.loads(process.stdout))
        TRACES[self._testMethodName] = results
        self.assertEqual([result["exit_code"] for result in results], [1, 0, 0])
        self.assertEqual([result["send_calls"] for result in results], [1, 0, 0])
        self.assertEqual(results[1]["report"]["status"], "NOTIFICATION_ACK_RECOVERED_AND_VERIFIED")
        self.assertEqual(results[2]["report"]["status"], "NO_PENDING_NOTIFICATION")

    def test_code_rollback_retains_ledger_ack_without_renotification(self):
        self.promote()
        self.assertEqual(self.run_dispatch()[0], 0)
        prefix = self.reg.LEDGER.read_bytes()
        previous = SOURCE
        try:
            globals()["SOURCE"] = BASE / "evidence/initial/10_scripts"
            self.restart()
            code, report = self.run_dispatch()
        finally:
            globals()["SOURCE"] = previous
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "NO_PENDING_NOTIFICATION")
        self.assertEqual(prefix, self.reg.LEDGER.read_bytes())
        self.assertEqual(len(self.sent), 1)

    def test_ack_is_idempotent_and_append_only(self):
        manifest = self.manifest()
        self.reg.refresh()
        before = self.reg.LEDGER.read_bytes()
        identity = self.reg.manifest_identity(manifest)["delivery_identity"]
        self.assertTrue(self.reg.acknowledge_notification(identity))
        after = self.reg.LEDGER.read_bytes()
        self.assertTrue(after.startswith(before))
        self.assertFalse(self.reg.acknowledge_notification(identity))
        self.assertEqual(after, self.reg.LEDGER.read_bytes())

    def test_baseline_and_legacy_registered_identities_can_ack(self):
        for event_type in ("DISCOVERED_AT_MIGRATION_BASELINE", "MIGRATED_LEGACY_ACCEPTANCE_ASSERTION"):
            with self.subTest(event_type=event_type):
                manifest = self.manifest(event_type)
                identity = self.reg.manifest_identity(manifest)
                self.reg.append_event({**identity, "event_type": event_type,
                                       "status": "BASELINE_EXISTING_UNREVIEWED",
                                       "canonical_accepted": False}, known_ids=set())
                self.assertTrue(self.reg.acknowledge_notification(identity["delivery_identity"]))
        self.assertEqual(self.reg.project(self.ledger(), 0)["canonical_accepted_count"], 0)

    def test_ack_after_concurrent_acceptance_of_promoted_delivery(self):
        manifest, identity = self.promote()
        self.acceptance(manifest)
        self.assertEqual(self.reg.refresh()["canonical_accepted_count"], 1)
        self.assertTrue(self.reg.acknowledge_notification(identity))
        state = self.reg.project(self.ledger(), 0)
        self.assertEqual(state["canonical_accepted_count"], 1)
        self.assertIn(identity, state["notified_delivery_identities"])

    def test_historical_discovery_is_retained_and_not_auto_accepted(self):
        self.manifest(role="HISTORICAL_FROZEN_DELIVERY")
        self.manifest("attachment", role="HISTORICAL_ATTACHMENT")
        self.manifest("dependency", role="PACKAGE_MANIFEST_DEPENDENCY")
        state = self.reg.refresh()
        self.assertEqual(state["delivery_count"], 3)
        self.assertEqual(state["pending_notification_count"], 0)
        self.assertEqual(state["canonical_accepted_count"], 0)
        raw = self.reg.LEDGER.read_bytes()
        self.restart()
        self.reg.refresh()
        self.assertEqual(raw, self.reg.LEDGER.read_bytes())

    def test_receipts_are_target_bound_and_incomplete_tail_is_not_trusted(self):
        identity = "b" * 64
        row = {"schema_version": "canonical_delivery_notification_dispatch_v2",
               "status": "DELIVERY_SEND_CONFIRMED", "send_confirmed": True,
               "target": "offline:other", "delivery_identities": [identity]}
        self.dispatch.append_receipt(row)
        self.assertEqual(self.dispatch.confirmed_identities("offline:no-network", {}), set())
        row["target"] = "offline:no-network"
        with self.dispatch.RECEIPTS.open("ab") as stream:
            stream.write(json.dumps(row).encode())
        diagnostics = {}
        self.assertEqual(self.dispatch.confirmed_identities("offline:no-network", diagnostics), set())
        self.assertTrue(diagnostics["truncated_final_row"])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        root = Path(sys.argv[2]).resolve()
        assert root.is_relative_to(RUNS.resolve()) and root.is_dir()
        harness = DeliveryTests()
        harness.root, harness.sent = root, []
        harness.transport = subprocess.CompletedProcess([], 0, '{"success":true}', "")
        with patch.dict(os.environ, {"QF_ROOT": str(root),
                                   "QF_HUB_ACCEPTANCE_SIGNING_KEY": TEST_KEY,
                                   "QUANT_FABRIC_DELIVERY_NOTIFICATION_TARGET": "offline:no-network"}):
            harness.restart()
            if sys.argv[3] == "fail-ack":
                with patch.object(harness.dispatch, "acknowledge_notification", side_effect=OSError("process crash boundary")):
                    code, report = harness.run_dispatch()
            else:
                code, report = harness.run_dispatch()
        print(json.dumps({"exit_code": code, "report": report,
                          "send_calls": len(harness.sent), "pid": os.getpid()}))
        raise SystemExit(0)
    output = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DeliveryTests)
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    report = {"source": str(SOURCE), "tests_run": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors),
              "source_sha256": hashlib.sha256((SOURCE / "canonical_delivery_registry.py").read_bytes()).hexdigest(),
              "dispatch_sha256": hashlib.sha256(DISPATCH_SOURCE.read_bytes()).hexdigest(),
              "output": output.getvalue(), "traces": TRACES, "offline": True,
              "transport_calls_mocked": True, "independent_acceptance": False}
    if len(sys.argv) > 1:
        target = BASE / "evidence" / sys.argv[1]
        with target.open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
    print(output.getvalue())
    print(json.dumps({key: value for key, value in report.items() if key not in {"output", "traces"}}))
    raise SystemExit(not result.wasSuccessful())
