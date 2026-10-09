"""Pure local original-publisher delta fixtures, never real review or remote publication."""
import contextlib
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
WORKSPACE = HERE.parents[1]
OLD = HERE.parent / "worker-d-io-deployment-preparation/bootstrap-binding-delta/prepared"
DELTA = HERE.parent / "worker165-tzdata-candidate"
SCRIPT = HERE / "publish_worker165.py"
TEST_WORK = HERE / "test-work"
TEST_WORK.mkdir(exist_ok=True)
CASES = []
BLOCKED = {"network": 0, "subprocess": 0, "outside_write": 0}


def audit(event, args):
    if event.startswith("socket."):
        BLOCKED["network"] += 1
        raise AssertionError("fixture_network_forbidden")
    if event in {"subprocess.Popen", "os.system", "os.posix_spawn"}:
        BLOCKED["subprocess"] += 1
        raise AssertionError("fixture_subprocess_forbidden")
    targets = []
    if event == "open" and not isinstance(args[0], int):
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            targets.append(args[0])
    if event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime"}:
        targets.append(args[0])
    if event in {"os.rename", "os.link", "os.symlink"}:
        targets.append(args[1])
        if event == "os.rename":
            targets.append(args[0])
    for target in targets:
        if not isinstance(target, (str, bytes, os.PathLike)):
            continue
        path = Path(target)
        # rmtree's descriptor-relative names belong to the sole temp root.
        if path.is_absolute() and not path.absolute().is_relative_to(TEST_WORK):
            BLOCKED["outside_write"] += 1
            raise AssertionError("write_outside_isolated_fixture")


sys.addaudithook(audit)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def load_publisher():
    spec = importlib.util.spec_from_file_location("fixture_publisher165", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Fixture:
    def __init__(self, root):
        self.root = root
        self.base, self.packages = root / "candidate", root / "packages"
        self.base.mkdir()
        self.packages.mkdir()
        (self.base / "review").mkdir()
        self.pub = load_publisher()
        self.pub.BASE, self.pub.PACKAGES = self.base, self.packages
        self.pub.STATE = root / "latest-node.json"
        self.pub.PUBLICATION_LOCK, self.pub.CONTROL_LOCK = root / "worker-publication.lock", root / "cycle.lock"
        self.current_zip = self.packages / "local-worker-client_windows_v1.zip"
        self.current_manifest = self.packages / "local-worker-client_windows_v1_manifest.json"
        self.new_zip = self.base / "local-worker-client_windows_v1.1.23.165.zip"
        self.new_manifest = self.base / "local-worker-client_windows_v1.1.23.165_manifest.json"
        self.named = self.packages / self.new_zip.name
        self.receipt = self.base / "publication.json"
        shutil.copyfile(OLD / "local-worker-client_windows_v1.1.23.164.zip", self.current_zip)
        shutil.copyfile(OLD / "local-worker-client_windows_v1.1.23.164_manifest.json", self.current_manifest)
        shutil.copyfile(DELTA / "prepared" / self.new_zip.name, self.new_zip)
        shutil.copyfile(DELTA / "prepared" / self.new_manifest.name, self.new_manifest)
        shutil.copyfile(HERE / "binding-delta-MANIFEST.json", self.base / "binding-delta-MANIFEST.json")
        self.state = {"timestamp": datetime.now(timezone.utc).isoformat(), "worker_version": "1.1.23.164",
            "package_hash": self.pub.OLD_ZIP, "runtime_source_hash": self.pub.OLD_SOURCE,
            "startup_owner": "task_scheduler_worker_host", "current_task": "", "current_claim_id": "",
            "runtime_instance_id": "unsigned-fixture-generation-A", "worker_generation": "unsigned-fixture-generation-A"}
        self.write_state()
        self.source_review = self.base / "review/bootstrap-results.json"
        self.source_review.write_bytes(encoded({"fixture": True, "not_actual_independent_review": True}))
        self.review = {"fixture": True, "not_actual_independent_review": True,
            "verdict": "QUALIFIED_FIXED_WORKER_NATIVE_D_READONLY_BOOTSTRAP", "scope": self.pub.SCOPE,
            "package_sha256": self.pub.NEW_ZIP, "manifest_sha256": self.pub.NEW_MANIFEST,
            "source_hash": self.pub.NEW_SOURCE, "manifest_identity_hash": self.pub.NEW_MANIFEST_IDENTITY,
            "binding_delta_manifest_sha256": self.pub.BINDING_DELTA_MANIFEST,
            "publisher_sha256": sha(SCRIPT.read_bytes()), "bootstrap_review_sha256": sha(self.source_review.read_bytes()),
            "native_qualification_only": True, "source_scope_qualified": True, "publisher_scope_qualified": True,
            "formal_research_activation_authorized": False, "model_execution_authorized": False,
            "freqtrade_switch_authorized": False, "blocking_findings": [],
            "Hermes_signature": False, "Registry_signature": False, "resource_grant": False}
        self.write_review()

    def write_state(self):
        self.pub.STATE.write_bytes(encoded({"workers": {"local-01": self.state}}))

    def write_review(self):
        self.review_path = self.base / "review/results.json"
        self.review_path.write_bytes(encoded(self.review))
        self.review_sha = sha(self.review_path.read_bytes())

    def run(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.pub.main(["--review-sha256", self.review_sha])
        return json.loads(output.getvalue())

    def pair(self):
        return sha(self.current_zip.read_bytes()), sha(self.current_manifest.read_bytes())

    def phase(self):
        return json.loads(self.receipt.read_bytes())["phase"] if self.receipt.exists() else None

    def assert_published(self, test):
        test.assertEqual(self.pair(), (self.pub.NEW_ZIP, self.pub.NEW_MANIFEST))
        test.assertEqual(self.phase(), self.pub.FINAL)
        test.assertEqual(sha(self.named.read_bytes()), self.pub.NEW_ZIP)
        test.assertEqual(self.named.stat().st_nlink, 1)
        test.assertEqual(sha((self.base / "worker164-preimage.zip").read_bytes()), self.pub.OLD_ZIP)
        test.assertEqual(sha((self.base / "worker164-preimage-manifest.json").read_bytes()), self.pub.OLD_MANIFEST)


class PublisherDelta(unittest.TestCase):
    @contextlib.contextmanager
    def fixture(self):
        with tempfile.TemporaryDirectory(dir=TEST_WORK) as directory:
            yield Fixture(Path(directory))

    def test_normal_publication_then_idempotent_readback_after_activation(self):
        with self.fixture() as f:
            result = f.run()
            f.assert_published(self)
            before = f.receipt.read_bytes()
            f.state.update(worker_version="1.1.23.165", current_task="fixture-next-task",
                           runtime_instance_id="fixture-activated-generation")
            f.write_state()
            with patch.object(f.pub.os, "replace", side_effect=AssertionError("no rewrite on completed replay")):
                replay = f.run()
            self.assertEqual(result, replay)
            self.assertEqual(f.receipt.read_bytes(), before)
            self.assertFalse(result["formal_hermes_acceptance"])
            self.assertFalse(result["freqtrade_switched"])
            CASES.append({"case": "publish_then_replay_after_native_state_change", "pass": True,
                          "preimage164_retained": True, "completed_replay_writes": 0})

    def test_missing_review_is_a_prewrite_gate_not_a_builder_receipt(self):
        with self.fixture() as f:
            f.review_path.unlink()
            with self.assertRaises(ValueError):
                f.run()
            self.assertEqual(f.pair(), (f.pub.OLD_ZIP, f.pub.OLD_MANIFEST))
            self.assertFalse(f.receipt.exists())
            f.review = {"status": "BUILDER_PASS_PENDING_FARADAY_INDEPENDENT_REVIEW"}
            f.write_review()
            with self.assertRaisesRegex(ValueError, "review_binding"):
                f.run()

    def test_review_pin_scope_and_independent_source_reference_guards(self):
        for field, wrong in (
            ("publisher_sha256", "0" * 64), ("binding_delta_manifest_sha256", "0" * 64),
            ("package_sha256", "0" * 64), ("manifest_identity_hash", "0" * 64),
            ("formal_research_activation_authorized", True), ("model_execution_authorized", True),
            ("freqtrade_switch_authorized", True), ("Hermes_signature", True),
            ("publisher_scope_qualified", False), ("source_scope_qualified", False),
            ("blocking_findings", ["fixture-unresolved"]), ("native_qualification_only", 1)):
            with self.subTest(field=field), self.fixture() as f:
                f.review[field] = wrong
                f.write_review()
                with self.assertRaises(ValueError):
                    f.run()
                self.assertFalse(f.receipt.exists())
                self.assertEqual(f.pair(), (f.pub.OLD_ZIP, f.pub.OLD_MANIFEST))
        with self.fixture() as f:
            f.source_review.write_bytes(b"fixture-wrong-source-review")
            with self.assertRaisesRegex(ValueError, "bootstrap_review_identity"):
                f.run()

    def test_both_original_locks_block_without_publication(self):
        for lock in ("PUBLICATION_LOCK", "CONTROL_LOCK"):
            with self.subTest(lock=lock), self.fixture() as f:
                with getattr(f.pub, lock).open("a") as held:
                    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with self.assertRaises(BlockingIOError):
                        f.run()
                self.assertFalse(f.receipt.exists())
                self.assertEqual(f.pair(), (f.pub.OLD_ZIP, f.pub.OLD_MANIFEST))

    def test_original_state_freshness_idle_identity_and_generation(self):
        variants = [
            {"worker_version": "1.1.23.162"}, {"current_task": "fixture-task"},
            {"current_claim_id": "fixture-claim"}, {"runtime_source_hash": "0" * 64},
            {"package_hash": "0" * 64}, {"startup_owner": "fixture-other"},
            {"runtime_instance_id": ""}, {"worker_generation": "fixture-other-generation"},
            {"timestamp": (datetime.now(timezone.utc) - timedelta(seconds=121)).isoformat()},
            {"timestamp": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()}]
        for change in variants:
            with self.subTest(change=change), self.fixture() as f:
                f.state.update(change)
                f.write_state()
                with self.assertRaises(ValueError):
                    f.run()
                self.assertFalse(f.receipt.exists())

    def test_existing165_name_even_matching_bytes_is_not_taken_over(self):
        with self.fixture() as f:
            shutil.copyfile(f.new_zip, f.named)
            with self.assertRaisesRegex(ValueError, "exists_before_transaction"):
                f.run()
            self.assertFalse(f.receipt.exists())
            self.assertEqual(f.pair(), (f.pub.OLD_ZIP, f.pub.OLD_MANIFEST))

    def test_exact_preimage_candidate_and_delta_manifest_guards(self):
        for target in ("current_zip", "current_manifest", "new_zip", "new_manifest", "binding"):
            with self.subTest(target=target), self.fixture() as f:
                path = f.base / "binding-delta-MANIFEST.json" if target == "binding" else getattr(f, target)
                path.write_bytes(b"fixture-foreign-byte-identity")
                before = f.pair()
                with self.assertRaises(ValueError):
                    f.run()
                self.assertEqual(f.pair(), before)
                self.assertFalse(f.named.exists())

    def test_each_durable_mutation_failure_resumes_same_transaction(self):
        cases = ["prepared_receipt_before", "link_intent_receipt_before", "link_after",
                 "named_receipt_before", "zip_intent_receipt_before", "zip_before", "zip_after",
                 "manifest_intent_receipt_before", "manifest_before", "manifest_after",
                 "final_receipt_before", "final_receipt_after"]
        for case in cases:
            with self.subTest(case=case), self.fixture() as f:
                real_replace, real_link = os.replace, os.link
                injected = []
                def replace(src, dst):
                    dst = Path(dst)
                    phase = json.loads(Path(src).read_bytes()).get("phase") if dst == f.receipt else None
                    targets = {
                        "prepared_receipt_before": dst == f.receipt and phase == "PREPARED",
                        "link_intent_receipt_before": dst == f.receipt and phase == "NAMED_LINK_INTENT",
                        "named_receipt_before": dst == f.receipt and phase == "NAMED_STAGED",
                        "zip_intent_receipt_before": dst == f.receipt and phase == "ZIP_SWAP_INTENT",
                        "zip_before": dst == f.current_zip, "zip_after": dst == f.current_zip,
                        "manifest_intent_receipt_before": dst == f.receipt and phase == "MANIFEST_SWAP_INTENT",
                        "manifest_before": dst == f.current_manifest, "manifest_after": dst == f.current_manifest,
                        "final_receipt_before": dst == f.receipt and phase == f.pub.FINAL,
                        "final_receipt_after": dst == f.receipt and phase == f.pub.FINAL}
                    hit = not injected and targets.get(case, False)
                    if hit and case.endswith("_before"):
                        injected.append(case)
                        raise OSError("unsigned-fixture-interruption-before")
                    real_replace(src, dst)
                    if hit:
                        injected.append(case)
                        raise OSError("unsigned-fixture-interruption-after")
                def link(src, dst):
                    real_link(src, dst)
                    if case == "link_after" and not injected:
                        injected.append(case)
                        raise OSError("unsigned-fixture-link-done-receipt-not-done")
                with patch.object(f.pub.os, "replace", side_effect=replace), patch.object(f.pub.os, "link", side_effect=link):
                    with self.assertRaises(OSError):
                        f.run()
                self.assertEqual(injected, [case])
                first_pair, first_phase = f.pair(), f.phase()
                f.run()
                f.assert_published(self)
                frozen = f.receipt.read_bytes()
                f.run()
                self.assertEqual(f.receipt.read_bytes(), frozen)
                CASES.append({"case": case, "first_phase": first_phase, "first_pair": first_pair,
                              "same_transaction_resumed": True, "final_phase": f.phase(), "idempotent": True})

    def test_partial_copy_retained_and_held_not_silently_replaced(self):
        with self.fixture() as f:
            def partial(reader, writer, *args, **kwargs):
                writer.write(reader.read(64))
                raise OSError("unsigned-fixture-partial-backup")
            with patch.object(f.pub.shutil, "copyfileobj", side_effect=partial):
                with self.assertRaises(OSError):
                    f.run()
            pre = f.base / "worker164-preimage.zip"
            partial_raw = pre.read_bytes()
            with self.assertRaisesRegex(ValueError, "existing_transaction_bytes_drift"):
                f.run()
            self.assertEqual(pre.read_bytes(), partial_raw)
            self.assertEqual(f.pair(), (f.pub.OLD_ZIP, f.pub.OLD_MANIFEST))
            CASES.append({"case": "partial_copy", "retained_bytes": 64,
                          "canonical_unchanged": True, "status": "HELD_ORIGINAL_RECONCILIATION"})

    def test_full_copy_interruption_before_return_can_resume(self):
        with self.fixture() as f:
            real_copy = shutil.copyfileobj
            count = []
            def copy_then_stop(reader, writer, *args, **kwargs):
                real_copy(reader, writer, *args, **kwargs)
                if not count:
                    count.append(True)
                    raise OSError("unsigned-fixture-full-backup-complete")
            with patch.object(f.pub.shutil, "copyfileobj", side_effect=copy_then_stop):
                with self.assertRaises(OSError):
                    f.run()
            f.run()
            f.assert_published(self)

    def test_named_no_replace_race_preserves_foreign_file(self):
        with self.fixture() as f:
            real_link = os.link
            def race(src, dst):
                Path(dst).write_bytes(b"fixture-foreign-name-owner")
                real_link(src, dst)
            with patch.object(f.pub.os, "link", side_effect=race):
                with self.assertRaises(FileExistsError):
                    f.run()
            with self.assertRaisesRegex(ValueError, "link_recovery_identity"):
                f.run()
            self.assertEqual(f.named.read_bytes(), b"fixture-foreign-name-owner")
            self.assertEqual(f.pair(), (f.pub.OLD_ZIP, f.pub.OLD_MANIFEST))

    def test_state_or_canonical_drift_during_stage_is_not_overwritten(self):
        for kind in ("generation", "busy", "canonical"):
            with self.subTest(kind=kind), self.fixture() as f:
                real_copy = shutil.copyfileobj
                changed = []
                def copy_and_drift(reader, writer, *args, **kwargs):
                    real_copy(reader, writer, *args, **kwargs)
                    if not changed:
                        changed.append(True)
                        if kind == "generation":
                            f.state.update(runtime_instance_id="fixture-B", worker_generation="fixture-B")
                            f.write_state()
                        elif kind == "busy":
                            f.state["current_claim_id"] = "fixture-other-claim"
                            f.write_state()
                        else:
                            f.current_manifest.write_bytes(b"fixture-foreign-canonical")
                with patch.object(f.pub.shutil, "copyfileobj", side_effect=copy_and_drift):
                    with self.assertRaises(ValueError):
                        f.run()
                self.assertEqual(sha(f.current_zip.read_bytes()), f.pub.OLD_ZIP)
                self.assertFalse(f.named.exists())
                if kind == "canonical":
                    self.assertEqual(f.current_manifest.read_bytes(), b"fixture-foreign-canonical")

    def test_mid_zip_swap_busy_is_held_until_original_generation_is_fresh(self):
        with self.fixture() as f:
            real_replace = os.replace
            def busy_after_swap(src, dst):
                real_replace(src, dst)
                if Path(dst) == f.current_zip:
                    f.state["current_task"] = "fixture-later-claim"
                    f.write_state()
            with patch.object(f.pub.os, "replace", side_effect=busy_after_swap):
                with self.assertRaisesRegex(ValueError, "worker_not_fresh_idle164"):
                    f.run()
            self.assertEqual(f.pair(), (f.pub.NEW_ZIP, f.pub.OLD_MANIFEST))
            self.assertEqual(f.phase(), "ZIP_SWAP_INTENT")
            with self.assertRaises(ValueError):
                f.run()
            # Fixture-only state change represents a later real matching idle readback.
            f.state["current_task"] = ""
            f.write_state()
            f.run()
            f.assert_published(self)

    def test_resume_binds_same_review_and_original_preimages(self):
        for kind in ("review", "preimage"):
            with self.subTest(kind=kind), self.fixture() as f:
                real_replace = os.replace
                def stop_manifest(src, dst):
                    if Path(dst) == f.current_manifest:
                        raise OSError("unsigned-fixture-stop-manifest")
                    real_replace(src, dst)
                with patch.object(f.pub.os, "replace", side_effect=stop_manifest):
                    with self.assertRaises(OSError):
                        f.run()
                if kind == "review":
                    f.review["fixture_later_receipt"] = True
                    f.write_review()
                else:
                    (f.base / "worker164-preimage.zip").write_bytes(b"fixture-preimage-drift")
                before = f.pair()
                with self.assertRaises(ValueError):
                    f.run()
                self.assertEqual(f.pair(), before)

    def test_finished_manifest_swap_receipt_recovery_needs_no_fake_idle164(self):
        with self.fixture() as f:
            real_replace = os.replace
            def fail_final(src, dst):
                if Path(dst) == f.receipt and json.loads(Path(src).read_bytes())["phase"] == f.pub.FINAL:
                    raise OSError("unsigned-fixture-final-receipt-failure")
                real_replace(src, dst)
            with patch.object(f.pub.os, "replace", side_effect=fail_final):
                with self.assertRaises(OSError):
                    f.run()
            self.assertEqual(f.phase(), "MANIFEST_SWAP_INTENT")
            f.state.update(worker_version="1.1.23.165", current_task="fixture-next")
            f.write_state()
            f.run()
            f.assert_published(self)

    def test_completed_replay_requires_named_and_preimage_no_auto_repair(self):
        for kind in ("named_missing", "named_foreign", "named_hardlink", "preimage_missing"):
            with self.subTest(kind=kind), self.fixture() as f:
                f.run()
                if kind == "named_missing":
                    f.named.unlink()
                elif kind == "named_foreign":
                    f.named.write_bytes(b"fixture-foreign-after-publication")
                elif kind == "named_hardlink":
                    os.link(f.named, f.packages / "fixture-foreign-link")
                else:
                    (f.base / "worker164-preimage.zip").unlink()
                with self.assertRaises(ValueError):
                    f.run()
                self.assertEqual(f.pair(), (f.pub.NEW_ZIP, f.pub.NEW_MANIFEST))

    def test_source_default_routes_are_original_not_local_new_sibling_lock(self):
        pub = load_publisher()
        self.assertEqual(str(pub.PUBLICATION_LOCK),
            "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/"
            "g1g2-ascent-20260926/factory-governance-sop219-20261009/worker-publication.lock")
        self.assertEqual(str(pub.CONTROL_LOCK), "/run/lock/quant-fabric-canonical-control-cycle.lock")
        self.assertEqual(str(pub.PACKAGES), "/opt/quant-fabric/11_packages")


if __name__ == "__main__":
    program = unittest.main(verbosity=2, exit=False)
    print("CASES=" + json.dumps({"records": CASES, "blocked_attempts": BLOCKED}, sort_keys=True))
    raise SystemExit(0 if program.result.wasSuccessful() else 1)

