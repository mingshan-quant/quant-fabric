"""Synthetic transport/state tests; no Windows adoption or Hub request is claimed."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

RUNTIME = Path(os.environ.get("QF_WINDOWS_RUNTIME", (Path(__file__).resolve().parents[1] / ("core" if (Path(__file__).resolve().parents[1] / "core").is_dir() else "producer/windows_runtime"))))
sys.path.insert(0, str(RUNTIME / "producer"))
import pack_new as P
import supply_core as S


class Meter(io.BytesIO):
    def __init__(self, raw):
        super().__init__(raw)
        self.read_sizes = []
    def read(self, size=-1):
        self.read_sizes.append(size)
        return super().read(size)


def http_error(code=422, reason="intake_capacity_reached", raw=None):
    stream = Meter(raw if raw is not None else json.dumps({"detail": reason}).encode())
    return urllib.error.HTTPError("https://synthetic.invalid/not-logged", code,
                                  "do-not-log-secret-message", {}, stream), stream


class UploadRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path, self.row = self.make_item("test-producer-item21-P1-r40v1")
        S.atomic(self.root / "state/continuation.json", {"active_research": "unchanged"})
        self.research_before = (self.root / "state/continuation.json").read_bytes()
    def tearDown(self):
        self.temp.cleanup()
    def make_item(self, pid):
        manifest = {"schema_version": 1, "producer_id": "synthetic-producer", "test": True,
                    "package_version": pid, "signature": "0" * 128}
        mh = S.digest(P.C.canonical_bytes({k: v for k, v in manifest.items() if k != "signature"}))
        archive = self.root / "packages" / (pid + ".zip")
        archive.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for name in P.FILES:
                z.writestr(name, b"{}")
            z.writestr("manifest.json", json.dumps(manifest).encode())
        row = {"schema_version": 1, "package_id": pid, "zip": str(archive),
               "archive_sha256": S.file_hash(archive), "manifest_sha256": mh,
               "status": "QUEUED", "attempts": 0, "next_attempt_epoch": 0}
        path = self.root / "outbox" / (pid + ".queued")
        S.atomic(path, row)
        return path, row
    def current(self):
        return S.load(self.path)
    def due(self):
        row = self.current(); row["next_attempt_epoch"] = 0; S.atomic(self.path, row)
    def send(self, exc=None, receipt=None):
        calls = []
        def open_request(req, timeout):
            calls.append((req, timeout))
            if exc is not None:
                raise exc
            return io.BytesIO(json.dumps(receipt or {
                "receipt_id": "package-" + self.row["manifest_sha256"], "status": "VERIFIED",
                "manifest_sha256": self.row["manifest_sha256"]}).encode())
        module = SimpleNamespace(HUB="https://synthetic.invalid", opener=lambda: SimpleNamespace(open=open_request))
        with patch.dict(sys.modules, {"refresh_hub_status": module}):
            result = P.upload_once(self.root)
        self.assertEqual((self.root / "state/continuation.json").read_bytes(), self.research_before)
        return result, calls
    def held(self):
        row = self.current()
        row.update(status="NEEDS_REPAIR", attempts=2, same_error_count=2, last_error="422")
        S.atomic(self.path, row)
        return row
    def recovery_args(self, mode="diagnose_legacy_422"):
        row = self.current()
        return dict(expected_outbox_sha256=S.file_hash(self.path),
                    expected_archive_sha256=row["archive_sha256"],
                    expected_manifest_sha256=row["manifest_sha256"],
                    expected_attempts=row["attempts"], evidence_sha256="e" * 64, mode=mode)
    def recover(self, **changes):
        args = self.recovery_args(); args.update(changes)
        return P.requeue_one(self.root, self.row["package_id"], **args)

    def test_capacity_repeated_is_retry_with_bounded_backoff_and_history(self):
        for _ in range(9):
            self.due(); result, calls = self.send(http_error()[0])
            self.assertEqual(result["state"], "RETRY"); self.assertEqual(len(calls), 1)
        row = self.current()
        self.assertEqual(row["attempts"], 9)
        self.assertEqual(row["last_error_detail"]["category"], "CAPACITY")
        self.assertEqual(len(row["error_history"]), 1)
        self.assertEqual(row["error_history"][0]["count"], 9)
        self.assertLessEqual(row["next_attempt_epoch"] - int(P.time.time()), 3600)
    def test_contract_rejection_holds_after_two_same_reasons(self):
        for index in range(2):
            self.due(); result, _ = self.send(http_error(reason="manifest_schema")[0])
            self.assertEqual(result["state"], "RETRY" if index == 0 else "NEEDS_REPAIR")
        self.assertEqual(self.current()["last_error_detail"]["reason"], "manifest_schema")

    def test_actual_turnover_and_environment_reasons_remain_retryable(self):
        for reason in sorted(P.CAPACITY_REASONS | P.SERVER_STATE_REASONS):
            with self.subTest(reason=reason):
                for _ in range(3):
                    self.due(); result, calls = self.send(http_error(reason=reason)[0])
                    self.assertEqual((result["state"], len(calls)), ("RETRY", 1))
                row = self.current()
                self.assertEqual(row["last_error_detail"]["reason"], reason)
                self.assertIn(row["last_error_detail"]["category"], ("CAPACITY", "SERVER_STATE_WAIT"))
                self.assertLessEqual(row["next_attempt_epoch"] - int(P.time.time()), 3600)
    def test_different_reason_does_not_inherit_previous_same_count(self):
        self.send(http_error(reason="manifest_schema")[0]); self.due()
        self.send(http_error(reason="producer_not_registered")[0])
        self.assertEqual(self.current()["same_error_count"], 1)
        self.assertEqual(len(self.current()["error_history"]), 2)
    def test_unknown_422_is_not_capacity(self):
        for _ in range(2):
            self.due(); self.send(http_error(reason="possibly-full-unknown")[0])
        self.assertEqual(self.current()["status"], "NEEDS_REPAIR")
        self.assertEqual(self.current()["last_error_detail"]["reason"], "UNKNOWN")

    def test_audited_server_state_literals_do_not_invalidate_the_signed_package(self):
        # Fixed server literals from rejected_retention_v1/research_result_v1,
        # not a loop over the implementation's classification set.
        for reason in ("retention_ledger_inconsistent", "retention_backup_missing",
                       "retention_backup_hash", "retention_backup_size",
                       "retention_backup_extra_pending", "retention_backup_conflict",
                       "retention_consumer_schema_unknown", "retention_selection_schema_unknown",
                       "retention_inventory_bound", "research_result_storage_unknown",
                       "research_result_storage_schema_unknown", "research_result_storage_integrity"):
            with self.subTest(reason=reason):
                original = Path(self.row['zip']).read_bytes()
                for _ in range(3):
                    self.due()
                    result, _ = self.send(http_error(reason=reason)[0])
                    self.assertEqual(result['state'], 'RETRY')
                self.assertEqual(self.current()['last_error_detail']['category'], 'SERVER_STATE_WAIT')
                self.assertEqual(Path(self.row['zip']).read_bytes(), original)
    def test_status_classification(self):
        for code, category in ((401, "AUTH"), (403, "AUTH"), (429, "TRANSIENT_HTTP"),
                               (408, "TRANSIENT_HTTP"), (425, "TRANSIENT_HTTP"),
                               (500, "TRANSIENT_HTTP"), (503, "TRANSIENT_HTTP"), (400, "CONTRACT_OR_REQUEST")):
            with self.subTest(code=code):
                detail = P.safe_upload_error(http_error(code)[0])
                self.assertEqual(detail["category"], category)
                self.assertNotEqual(detail["category"], "CAPACITY")
    def test_oversized_body_only_bounded_read(self):
        error, meter = http_error(raw=b"X" * 9000)
        detail = P.safe_upload_error(error)
        self.assertEqual(meter.read_sizes, [4097])
        self.assertEqual(detail["body_bytes_read"], 4097)
        self.assertTrue(detail["body_truncated"])
        self.assertEqual(detail["reason"], "UNKNOWN")
    def test_malformed_duplicate_and_extra_keys_are_unknown(self):
        for raw in (b"not json", b'{"detail":"intake_capacity_reached","detail":"manifest_schema"}',
                    b'{"detail":["intake_capacity_reached"]}', b'{"detail":null}',
                    b'{"detail":"intake_capacity_reached","token":"secret"}',
                    b'{"detail":{"token":"secret"}}', b'{"detail":"\\ud800"}'):
            with self.subTest(raw=raw[:20]):
                detail = P.safe_upload_error(http_error(raw=raw)[0])
                self.assertEqual(detail["reason"], "UNKNOWN")
                self.assertNotEqual(detail["category"], "CAPACITY")
    def test_reflected_secret_not_in_outputs_outbox_or_logs(self):
        secret = "FICTIONAL_SENSITIVE_TOKEN_94bb"
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.send(http_error(reason=secret)[0])
        self.assertNotIn(secret, out.getvalue() + err.getvalue())
        for p in self.root.rglob("*"):
            if p.is_file(): self.assertNotIn(secret.encode(), p.read_bytes())
    def test_local_exception_text_never_logged(self):
        self.send(RuntimeError("FICTIONAL_SECRET_NO_LOG"))
        self.assertEqual(self.current()["last_error_detail"]["reason"], "UNKNOWN_EXCEPTION")
        self.assertNotIn("FICTIONAL_SECRET_NO_LOG", self.path.read_text())
    def test_pending_backoff_and_held_items_do_not_send(self):
        self.send(http_error()[0])
        self.assertEqual(self.send()[1], [])
        self.held(); original = self.path.read_bytes()
        self.assertEqual(self.send()[1], [])
        self.assertEqual(self.path.read_bytes(), original)
    def test_pause_upload_preserves_research_and_outbox(self):
        S.atomic(self.root / "state/research_control.json", {"schema_version": 1, "pause_new": False, "pause_upload": True})
        original = self.path.read_bytes()
        result, calls = self.send()
        self.assertEqual((result["state"], calls), ("UPLOAD_PAUSED", []))
        self.assertEqual(self.path.read_bytes(), original)
    def test_success_preserves_existing_error_history_and_identity(self):
        self.send(http_error()[0]); self.due()
        prior = self.current(); result, _ = self.send()
        self.assertEqual(result["state"], "VERIFIED")
        self.assertEqual(self.current()["error_history"], prior["error_history"])
        self.assertEqual(self.current()["archive_sha256"], self.row["archive_sha256"])
        self.assertEqual(self.current()["attempts"], 2)
    def test_receipt_missing_hash_or_wrong_receipt_id_never_completes_probe(self):
        for mutate in (lambda r: r.pop("manifest_sha256"),
                       lambda r: r.update(receipt_id="unbound"),
                       lambda r: r.update(manifest_sha256="0" * 64)):
            with self.subTest(mutate=mutate):
                S.atomic(self.path, self.row); self.held(); self.recover()
                receipt = {"status": "VERIFIED", "receipt_id": "package-" + self.row["manifest_sha256"],
                           "manifest_sha256": self.row["manifest_sha256"]}
                mutate(receipt)
                result, calls = self.send(receipt=receipt)
                self.assertEqual((result["state"], len(calls)), ("NEEDS_REPAIR", 1))
                self.assertEqual(self.current()["last_error_detail"]["reason"], "receipt_identity")
                self.assertEqual(self.current()["attempts"], 3)
                self.assertNotIn("receipt", self.current())
                self.assertEqual(self.send()[1], [])
    def test_repeated_invalid_receipt_holds_regular_upload(self):
        for _ in range(2):
            self.due(); self.send(receipt={"status": "VERIFIED", "receipt_id": "unbound"})
        self.assertEqual(self.current()["status"], "NEEDS_REPAIR")
    def test_duplicate_receipt_key_is_not_accepted(self):
        self.held(); self.recover()
        raw = ('{"status":"VERIFIED","status":"VERIFIED","manifest_sha256":"' +
               self.row["manifest_sha256"] + '","receipt_id":"package-' + self.row["manifest_sha256"] + '"}').encode()
        module = SimpleNamespace(HUB="https://synthetic.invalid", opener=lambda: SimpleNamespace(open=lambda *a, **k: io.BytesIO(raw)))
        with patch.dict(sys.modules, {"refresh_hub_status": module}):
            self.assertEqual(P.upload_once(self.root)["state"], "NEEDS_REPAIR")
        self.assertEqual(self.current()["last_error_detail"]["reason"], "receipt_schema")
    def test_history_bound_holds_without_erasing_or_sending(self):
        row = self.current(); row["error_history"] = [{"signature": str(i)} for i in range(64)]
        S.atomic(self.path, row)
        result, calls = self.send()
        self.assertEqual(result["state"], "NEEDS_REPAIR"); self.assertEqual(calls, [])
        self.assertEqual(self.current()["error_history"], row["error_history"])
    def test_legacy_error_original_preserved_before_new_error(self):
        row = self.held(); row["status"] = "RETRY"; S.atomic(self.path, row)
        original = self.path.read_bytes()
        self.send(http_error()[0])
        snapshot = self.current()["legacy_error_snapshot"]
        self.assertEqual((self.path.parent / "recovery" / snapshot["filename"]).read_bytes(), original)
        self.assertEqual(self.current()["attempts"], 3)
    def test_recovery_wrong_cas_attempts_hash_or_state_rejects(self):
        self.held()
        for changes in ({"expected_outbox_sha256": "0" * 64}, {"expected_archive_sha256": "0" * 64},
                        {"expected_manifest_sha256": "0" * 64}, {"expected_attempts": 99}):
            with self.subTest(changes=changes):
                before = self.path.read_bytes()
                with self.assertRaises(ValueError): self.recover(**changes)
                self.assertEqual(before, self.path.read_bytes())
        row = self.current(); row["status"] = "VERIFIED"; S.atomic(self.path, row)
        with self.assertRaises(ValueError): self.recover()
    def test_recovery_tampered_archive_rejects(self):
        self.held(); Path(self.row["zip"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "outbox_archive_identity"): self.recover()
    def test_recovery_backup_symlink_rejects_without_writing_target(self):
        self.held(); target = self.root / "outside-outbox"; target.mkdir()
        (self.path.parent / "recovery").symlink_to(target, target_is_directory=True)
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "recovery_backup_path"): self.recover()
        self.assertEqual(self.path.read_bytes(), before); self.assertEqual(list(target.iterdir()), [])
    def test_recovery_manifest_actual_identity_not_just_outbox(self):
        self.held(); row = self.current(); row["manifest_sha256"] = "a" * 64; S.atomic(self.path, row)
        with self.assertRaisesRegex(ValueError, "recovery_manifest_identity"): self.recover()
    def test_recovery_does_not_infer_capacity_from_legacy_422(self):
        self.held()
        with self.assertRaisesRegex(ValueError, "recovery_capacity_not_proven"):
            self.recover(mode="capacity_released")
    def test_single_recovery_preserves_history_original_and_other_item(self):
        self.held(); before = self.path.read_bytes()
        other, _ = self.make_item("z-other-item"); other_before = other.read_bytes()
        archive_before = Path(self.row["zip"]).read_bytes()
        result = self.recover(); row = self.current()
        self.assertFalse(result["duplicate"]); self.assertEqual(row["attempts"], 2)
        self.assertEqual(row["last_error"], "422"); self.assertEqual(row["same_error_count"], 2)
        original = row["recovery_history"][0]["original"]
        self.assertEqual((self.path.parent / "recovery" / original["filename"]).read_bytes(), before)
        self.assertEqual(Path(self.row["zip"]).read_bytes(), archive_before)
        self.assertEqual(other.read_bytes(), other_before)
    def test_duplicate_recovery_is_idempotent_even_after_upload(self):
        self.held(); args = self.recovery_args()
        first = P.requeue_one(self.root, self.row["package_id"], **args)
        self.send(); before = self.path.read_bytes()
        again = P.requeue_one(self.root, self.row["package_id"], **args)
        self.assertTrue(again["duplicate"]); self.assertEqual(first["recovery_id"], again["recovery_id"])
        self.assertEqual(before, self.path.read_bytes())
    def test_legacy_probe_is_one_attempt_even_for_capacity_then_explicit_resume(self):
        self.held(); self.recover(); result, calls = self.send(http_error()[0])
        self.assertEqual((result["state"], len(calls)), ("NEEDS_REPAIR", 1))
        self.assertEqual(self.current()["attempts"], 3)
        self.due(); self.assertEqual(self.send()[1], [])
        with self.assertRaisesRegex(ValueError, "recovery_legacy_probe_not_eligible"): self.recover()
        history = self.current()["error_history"]
        self.recover(mode="capacity_released"); self.send()
        self.assertEqual(self.current()["status"], "VERIFIED")
        self.assertEqual(self.current()["attempts"], 4)
        self.assertEqual(self.current()["error_history"], history)
    def test_legacy_probe_permanent_error_stays_held(self):
        self.held(); self.recover(); self.send(http_error(reason="manifest_expired_or_future")[0])
        self.assertEqual(self.current()["status"], "NEEDS_REPAIR")
        with self.assertRaisesRegex(ValueError, "recovery_capacity_not_proven"):
            self.recover(mode="capacity_released")
    def test_probe_intent_survives_interruption_without_second_attempt(self):
        self.held(); self.recover()
        with self.assertRaises(KeyboardInterrupt): self.send(KeyboardInterrupt())
        row = self.current()
        self.assertEqual(row["status"], "NEEDS_REPAIR"); self.assertEqual(row["attempts"], 3)
        self.assertNotIn("recovery_probe", row)
        self.assertEqual(self.send()[1], [])
        with self.assertRaisesRegex(ValueError, "recovery_legacy_probe_not_eligible"): self.recover()
    def test_recovery_crash_before_atomic_can_resume_from_same_backup(self):
        self.held(); args = self.recovery_args(); original = self.path.read_bytes()
        with patch.object(S, "atomic", side_effect=RuntimeError("synthetic_before_atomic")):
            with self.assertRaises(RuntimeError): P.requeue_one(self.root, self.row["package_id"], **args)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(len(list((self.path.parent / "recovery").glob("*.json"))), 1)
        self.assertFalse(P.requeue_one(self.root, self.row["package_id"], **args)["duplicate"])
    def test_recovery_crash_after_atomic_is_duplicate_on_resume(self):
        self.held(); args = self.recovery_args(); atomic = S.atomic
        def crash(path, value):
            atomic(path, value); raise RuntimeError("synthetic_after_atomic")
        with patch.object(S, "atomic", side_effect=crash):
            with self.assertRaises(RuntimeError): P.requeue_one(self.root, self.row["package_id"], **args)
        self.assertTrue(P.requeue_one(self.root, self.row["package_id"], **args)["duplicate"])
    def test_concurrent_upload_or_maintenance_rejected_by_original_lock(self):
        self.held()
        with S.lock(self.root / "state/.core-upload.lock", wait=False):
            with self.assertRaises(BlockingIOError): self.recover()
    def test_unsafe_package_selector_rejected(self):
        self.held()
        for pid in ("*", "../other", "all", ""):
            with self.subTest(pid=pid):
                with self.assertRaises(ValueError): P.requeue_one(self.root, pid, **self.recovery_args())


if __name__ == "__main__":
    unittest.main()
