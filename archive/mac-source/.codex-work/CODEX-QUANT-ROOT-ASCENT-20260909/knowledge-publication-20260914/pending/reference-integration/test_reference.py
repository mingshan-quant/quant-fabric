"""Isolated reference-plan tests; no remote, connector or production writes."""
import copy
import fcntl
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest

import prepare_reference as p


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = json.loads((p.H / "current-cas-inputs.json").read_bytes())
        cls.manifest = (p.N / "pending/pending-transfer-manifest.json").read_bytes()
        cls.support = (p.N / "support/submission-receipt.json").read_bytes()
        cls.plan, cls.before, cls.after, cls.cloud = p.prepare(cls.capture, cls.manifest, cls.support)

    def test_01_actual_plan_reproduces_frozen_candidates(self):
        for name, raw in (("REFERENCE_PLAN.json", p.encode(self.plan)),
                          ("index-before.json", self.before), ("index-after.json", self.after),
                          ("cloud-reference.pending-20260914-r1.json", self.cloud)):
            self.assertEqual((p.H / name).read_bytes(), raw)

    def test_02_only_google_reference_changes_c1_ownership_preserved(self):
        before, after = json.loads(self.before), json.loads(self.after)
        self.assertEqual(set(before), set(after))
        self.assertEqual({k:v for k,v in before.items() if k != "entries"},
                         {k:v for k,v in after.items() if k != "entries"})
        changed = []
        self.assertEqual(len(before["entries"]), len(after["entries"]))
        for old, new in zip(before["entries"], after["entries"]):
            self.assertEqual(old["role"], new["role"])
            if old != new:
                changed.append(old["role"])
        self.assertEqual(changed, ["google_upload"])
        self.assertEqual([e for e in after["entries"] if e["role"] != "google_upload"],
                         self.plan["preserved_entries"])

    def test_03_pending_and_support_scopes_do_not_promote(self):
        old = json.loads(next(r["text"] for r in self.capture["roles"]
                              if r["entry"]["role"] == "google_upload"))
        new = json.loads(self.cloud)
        for key, value in old.items():
            self.assertEqual(new[key], value)
        self.assertIs(new["published"], False)
        self.assertIsNone(new["google_readback"])
        self.assertIsNone(new["obsidian_mac_mirror_receipt"])
        self.assertEqual(new["support_submission_reference"]["status"],
                         "HUMAN_SUPPORT_ESCALATION_REQUESTED")
        self.assertIs(new["support_submission_reference"]["resolution_proved"], False)
        manifest = json.loads(self.manifest)
        for item in manifest["pending_transfer_items"]:
            self.assertIs(item["transfer_allowed"], False)
            self.assertIs(item["verified_03"], False)
            if item["historical"]:
                self.assertEqual(item["status"], "PENDING_SAFETY_REVIEW")
        for key in ("new_queue", "hub_apply_performed", "formal_acceptance"):
            self.assertIs(self.plan[key], False)

    def test_04_cas_replay_and_concurrent_writer(self):
        self.assertEqual(p.select(self.before, self.plan), "READY_REFERENCE_ONLY")
        self.assertEqual(p.select(self.after, self.plan), "DEDUP_NOOP_REVERIFY_TARGET_REFERENCES")
        changed = json.loads(self.after)
        changed["entries"][2]["recorded_at"] = "2026-09-14T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "INDEX_CAS_CONFLICT"):
            p.select(p.encode(changed), self.plan)

    def test_05_capture_or_payload_mutation_rejected(self):
        capture = copy.deepcopy(self.capture)
        capture["index"]["text"] += " "
        with self.assertRaisesRegex(ValueError, "INDEX_CAPTURE_HASH"):
            p.prepare(capture, self.manifest, self.support)
        capture = copy.deepcopy(self.capture)
        capture["roles"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "C1_ROLE_HASH"):
            p.prepare(capture, self.manifest, self.support)
        with self.assertRaisesRegex(ValueError, "DERIVED_MANIFEST_PIN"):
            p.prepare(self.capture, self.manifest + b" ", self.support)
        capture = copy.deepcopy(self.capture)
        capture["writer"]["text"] += "\n"
        with self.assertRaisesRegex(ValueError, "WRITER_PIN"):
            p.prepare(capture, self.manifest, self.support)

    def test_06_duplicate_role_and_stale_support_rejected(self):
        capture = copy.deepcopy(self.capture)
        index = json.loads(self.before)
        index["entries"].append(index["entries"][2])
        raw = p.encode(index)
        capture["index"].update(text=raw.decode(), sha256=p.sha(raw))
        with self.assertRaisesRegex(ValueError, "DUPLICATE_ROLE"):
            p.prepare(capture, self.manifest, self.support)
        support = json.loads(self.support)
        support["status"] = "READY_NOT_SUBMITTED"
        with self.assertRaisesRegex(ValueError, "SUPPORT_RECEIPT_SCOPE"):
            p.prepare(self.capture, self.manifest, p.encode(support))

    def test_07_actual_existing_writer_path_hash_lock_atomic_and_rollback(self):
        # Only captured definitions execute; its historical main() is never called.
        writer = types.ModuleType("isolated_existing_index_writer")
        exec(compile(self.capture["writer"]["text"], "captured-existing-writer", "exec"), writer.__dict__)
        with tempfile.TemporaryDirectory(dir=p.H, prefix="isolated-reference-") as directory:
            base = Path(directory).resolve()
            writer.BASE = base
            writer.INDEX = base / "knowledge/delivery-checkpoint.json"
            writer.LOCK = base / "knowledge/runtime/delivery-checkpoint.lock"
            writer.LOCK.parent.mkdir(parents=True)
            cloud_path = base / p.NEW_CLOUD
            cloud_path.parent.mkdir(parents=True)
            cloud_path.write_bytes(self.cloud)
            entry = next(e for e in json.loads(self.after)["entries"] if e["role"] == "google_upload")
            writer.validate_entry(entry)
            for invalid in (dict(entry, path="../outside.json"),
                            dict(entry, path="knowledge-publication-20260914/cloud.json"),
                            dict(entry, sha256="0" * 64)):
                with self.assertRaises(ValueError):
                    writer.validate_entry(invalid)
            link = cloud_path.with_name("symlink.json")
            link.symlink_to(cloud_path)
            with self.assertRaisesRegex(ValueError, "ENTRY_HASH"):
                writer.validate_entry(dict(entry, path=str(link.relative_to(base))))
            writer.INDEX.write_bytes(self.before)
            with writer.LOCK.open("a+") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with writer.LOCK.open("a+") as contender:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertEqual(p.select(writer.INDEX.read_bytes(), self.plan), "READY_REFERENCE_ONLY")
                writer.atomic_json(writer.INDEX, json.loads(self.after))
                self.assertEqual(writer.INDEX.read_bytes(), self.after)
                self.assertEqual(p.select(writer.INDEX.read_bytes(), self.plan),
                                 "DEDUP_NOOP_REVERIFY_TARGET_REFERENCES")
                writer.atomic_json(writer.INDEX, json.loads(self.before))
                self.assertEqual(writer.INDEX.read_bytes(), self.before)
                writer.validate_entry(entry)
            self.assertEqual(cloud_path.read_bytes(), self.cloud)
            self.assertEqual(list(writer.INDEX.parent.glob("*.tmp-*")), [])


if __name__ == "__main__":
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(ReferenceTests))
    receipt = {"schema": "qf_local_reference_integration_tests_v1", "tests": result.testsRun,
               "failures": len(result.failures), "errors": len(result.errors),
               "status": "PASS" if result.wasSuccessful() else "FAIL", "raw_output": stream.getvalue(),
               "plan_sha256": p.sha(p.encode(ReferenceTests.plan)),
               "existing_writer_sha256": p.WRITER_SHA,
               "scope": "LOCAL_ISOLATED_CAPTURED_WRITER_BEHAVIOR_NOT_HUB_APPLY",
               "test_sha256": p.sha(Path(__file__).read_bytes()),
               "hub_writes": 0, "google_calls": 0, "economic_calls": 0}
    raw = p.encode(receipt)
    destination = p.H / "test-results.json"
    if destination.exists():
        p.need(destination.read_bytes() == raw, "PRESERVE_PREVIOUS_TEST_RUN")
    else:
        with destination.open("xb") as file:
            file.write(raw)
    print(raw.decode(), end="")
    raise SystemExit(0 if result.wasSuccessful() else 1)
