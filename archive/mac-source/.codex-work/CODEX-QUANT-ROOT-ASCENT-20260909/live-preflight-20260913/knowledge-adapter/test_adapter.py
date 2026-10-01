"""Synthetic-only tests. Existing transaction tests run in this owned directory."""

from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import publish_knowledge as p
import finish_publication as f

HERE = Path(__file__).resolve().parent
ORIGINAL_M = p.M


class AdapterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="synthetic-", dir=HERE)
        self.addCleanup(temp.cleanup)
        self.m = Path(temp.name) / p.M.name
        self.b = self.m / "live-preflight-20260913"
        self.here = self.b / "knowledge-adapter"
        self.here.mkdir(parents=True)
        for key, value in {"B": self.b, "M": self.m, "HERE": self.here,
                           "REMOTE": str(self.b), "PARENT": str(self.m)}.items():
            context = patch.object(p, key, value)
            context.start()
            self.addCleanup(context.stop)
        no_transport = patch.object(p, "transport", side_effect=AssertionError("NO_REAL_TRANSPORT"))
        no_transport.start()
        self.addCleanup(no_transport.stop)
        self.facts = {"task_id": self.m.name, "whole_mission_complete": False,
                      "status": "SYNTHETIC_UNKNOWN_CHAIN", "economic_evidence_increment": 0,
                      "grant": {"expires_at": "2026-09-14T09:33:19Z", "settlement_found": False},
                      "engineering_commits": ["synthetic-only"]}
        self.put("OWNER_SCOPE.md", b"synthetic latest direct Owner task")
        self.put("intake-receipt.json", {"synthetic": True, "mission": self.m.name})
        self.put("delivery-facts.json", self.facts)
        manifest = self.put("frozen/delivery-manifest.json", {"synthetic": True})
        delivery = self.put("frozen/delivery-facts.json", self.facts)
        self.frozen = {"manifest": manifest, "delivery": delivery,
                       "acceptance_consumed": False, "qualified_review_claimed": False,
                       "registry_discovery": {"canonical_accepted": False, "status": "NEW_UNREVIEWED"}}
        self.put("frozen-receipt.json", self.frozen)
        for name in ["BUILDER_EVIDENCE.txt", "builder-readback.txt"]:
            self.put("cloud-delivery/" + name, b"synthetic package, no economic calculation")
        self.put("cloud-delivery/builder-connector-receipt.json",
                 {"id": "synthetic-id", "url": "https://drive.google.com/file/d/synthetic-id/view",
                  "success": True, "unattended_hub": False})
        self.native = {"at": datetime.now(timezone.utc).isoformat(), "files": {
            str(self.m / "knowledge/delivery-checkpoint.json"): {"sha256": "a" * 64},
            str(self.m / p.WRITER): {"sha256": p.WRITER_SHA},
            p.OBSERVER: {"sha256": p.OBSERVER_SHA},
            str(self.m / p.FINALIZER): {"sha256": p.FINALIZER_SHA}},
            "Google_preflight": {"background_auth_verified": False, "secret_values_read": False,
                                 "files_present": {"google_token.json": False, "google_client_secret.json": False},
                                 "status": "EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT"}}
        self.n = self.here / "preflight.json"
        self.put("knowledge-adapter/preflight.json", self.native)

    def put(self, name, value):
        raw = value if isinstance(value, bytes) else p.k.encode(value)
        path = self.b / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return {"path": str(path), "sha256": p.k.sha(raw), "bytes": len(raw)}

    def prepare(self):
        return p.prepare(self.n)

    def test_exact_source_facts_and_three_roles(self):
        request = self.prepare()
        records = p.k.build_records(self.m, request)
        source = p.k.parse(records["source-reference.json"])
        c = p.k.parse(records["coordination.json"])
        self.assertEqual(source["source_path"], str(self.b / "OWNER_SCOPE.md"))
        self.assertEqual(c["delivery_facts"], self.facts)
        self.assertTrue(c["authority_semantics"]["no_settlement_is_not_proof_of_remaining_allocation"])
        self.assertFalse(c["authority_semantics"]["publication_creates_grant"])
        self.assertFalse(c["qualified_review_claimed"])
        self.assertFalse(c["google_unattended"])
        self.assertEqual(len(records), 3)

    def test_prepare_replay_identical(self):
        self.assertEqual(self.prepare(), self.prepare())

    def test_final_facts_change_is_not_hardcoded(self):
        self.facts["status"] = "SYNTHETIC_NON_ECONOMIC_CHAIN_VERIFIED"
        self.facts["engineering_commits"] = [7000, 7001]
        self.put("delivery-facts.json", self.facts)
        self.frozen["delivery"] = self.put("frozen/delivery-facts.json", self.facts)
        self.put("frozen-receipt.json", self.frozen)
        self.prepare()
        c = p.k.parse((self.here / "inputs/coordination.json").read_bytes())
        self.assertEqual(c["delivery_facts"], self.facts)

    def test_unfrozen_facts_fail_before_records(self):
        self.put("delivery-facts.json", dict(self.facts, status="MUTATED"))
        with self.assertRaisesRegex(p.k.Error, "FINAL_FACTS_NOT_FROZEN"):
            self.prepare()
        self.assertFalse((self.here / "inputs").exists())

    def test_missing_final_facts_not_placeholder_success(self):
        (self.b / "delivery-facts.json").unlink()
        with self.assertRaises(p.k.Error):
            self.prepare()

    def test_wrong_frozen_hash_fail(self):
        self.frozen["manifest"]["sha256"] = "0" * 64
        self.put("frozen-receipt.json", self.frozen)
        with self.assertRaisesRegex(p.k.Error, "HASH_MISMATCH"):
            self.prepare()

    def test_wrong_mission_fail(self):
        self.facts["task_id"] = "other-mission"
        self.put("delivery-facts.json", self.facts)
        self.frozen["delivery"] = self.put("frozen/delivery-facts.json", self.facts)
        self.put("frozen-receipt.json", self.frozen)
        with self.assertRaisesRegex(p.k.Error, "FINAL_FACTS_MISSION"):
            self.prepare()

    def test_acceptance_advanced_not_demoted_to_pending(self):
        self.frozen["acceptance_consumed"] = True
        self.put("frozen-receipt.json", self.frozen)
        with self.assertRaisesRegex(p.k.Error, "ACCEPTANCE_ADVANCED"):
            self.prepare()

    def test_auth_presence_changed_no_secret_read_or_false_missing(self):
        self.native["Google_preflight"]["files_present"]["google_token.json"] = True
        self.put("knowledge-adapter/preflight.json", self.native)
        with self.assertRaisesRegex(p.k.Error, "AUTH_PROVENANCE_CHANGED"):
            self.prepare()

    def test_stale_preflight_fail(self):
        self.native["at"] = (datetime.now(timezone.utc) - timedelta(seconds=901)).isoformat()
        self.put("knowledge-adapter/preflight.json", self.native)
        with self.assertRaisesRegex(p.k.Error, "PREFLIGHT_STALE"):
            self.prepare()

    def test_changed_writer_fail(self):
        self.native["files"][str(self.m / p.WRITER)]["sha256"] = "0" * 64
        self.put("knowledge-adapter/preflight.json", self.native)
        with self.assertRaisesRegex(p.k.Error, "EXISTING_HELPER_CHANGED"):
            self.prepare()

    def test_cloud_mismatch_fail(self):
        self.put("cloud-delivery/builder-readback.txt", b"different")
        with self.assertRaisesRegex(p.k.Error, "GOOGLE_READBACK_BYTES"):
            self.prepare()

    def test_cloud_receipt_failure_fail(self):
        self.put("cloud-delivery/builder-connector-receipt.json", {"success": False})
        with self.assertRaisesRegex(p.k.Error, "GOOGLE_CONNECTOR_RECEIPT"):
            self.prepare()

    def test_duplicate_json_fail(self):
        self.put("frozen-receipt.json", b'{"manifest":{},"manifest":{}}')
        with self.assertRaisesRegex(p.k.Error, "DUPLICATE_JSON_KEY"):
            self.prepare()

    def test_cas_targets_only_three_roles(self):
        request = self.prepare()
        entries = [{"role": role, "path": p.PRIOR + "/" + name, "sha256": "b" * 64}
                   for role, name in p.k.ROLES.items()]
        preserved = {"role": "mac_mirror", "path": "old/mac.json", "sha256": "c" * 64}
        entries.append(preserved)
        before = {"schema": "mission-knowledge-index/v1", "mission": self.m.name, "entries": entries}
        target = p.k.index_target(p.k.encode(before), p.k.build_records(self.m, request), request["recorded_at"])
        self.assertEqual(target["entries"][-1], preserved)
        self.assertTrue(all(e["path"].startswith(p.TARGET + "/") for e in target["entries"][:3]))


if __name__ == "__main__":
    # Reuse the pinned transaction/recovery/Mac tests without modifying their files.
    old = ORIGINAL_M / "research-operating-20260913/knowledge-finalization-r2/test_knowledge_finalize.py"
    sys.modules["knowledge_finalize"] = p.k
    spec = importlib.util.spec_from_file_location("prior_synthetic_tests", old)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.HERE = HERE
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromTestCase(AdapterTests),
        unittest.defaultTestLoader.loadTestsFromTestCase(module.Tests)])
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    record = {"schema": "qf_live_knowledge_adapter_tests_v1", "at": datetime.now(timezone.utc).isoformat(),
              "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "success": result.wasSuccessful(), "synthetic_only": True, "Hub_writes": 0,
              "Google_calls": 0, "model_calls": 0, "Mac_pull_invocations": 0,
              "helper_sha256": p.FINALIZER_SHA, "log": stream.getvalue()}
    digest = p.k.sha(p.k.encode(record))
    p.k.immutable(HERE / ("test-result-" + digest + ".json"), p.k.encode(record))
    print(stream.getvalue())
    print(json.dumps({key: value for key, value in record.items() if key != "log"}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
