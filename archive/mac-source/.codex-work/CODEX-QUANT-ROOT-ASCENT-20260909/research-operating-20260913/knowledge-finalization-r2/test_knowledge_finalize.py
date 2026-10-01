"""Synthetic-only index transactions and Mac section readback; no cloud calls."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import knowledge_finalize as k

HERE = Path(__file__).resolve().parent
AT = "2026-09-13T05:00:00Z"


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "knowledge/runtime").mkdir(parents=True)
        def put(name, obj):
            raw = obj if type(obj) is bytes else k.encode(obj)
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            return {"path": name, "sha256": k.sha(raw)}
        self.put = put
        source = put("source.txt", b"synthetic owner continuation")
        manifest = put("frozen/manifest.json", {"synthetic": True})
        frozen = put("frozen-receipt.json", {"manifest": manifest, "acceptance_consumed": False})
        content = put("public-package.txt", b"synthetic public package")
        readback = put("readback.txt", b"synthetic public package")
        cloud = put("cloud.json", {"at": AT, "file_id": "synthetic-file-id", "sha256": content["sha256"],
                    "bytes": len(b"synthetic public package"), "full_utf8_readback": True})
        native = put("preflight.json", {"Google_preflight": {"background_auth_verified": False,
                    "status": "EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT"}})
        records = {
            "source_record": put("source-record.json", {"mission": k.MISSION, "source_path": source["path"], "source_sha256": source["sha256"]}),
            "coordination": put("coordination-record.json", {"mission": k.MISSION, "frozen_manifest": manifest,
                "canonical_acceptance": False, "whole_mission_complete": False, "qualified_review_claimed": False,
                "next_receiver": "existing Hermes qualified acceptance intake", "economic_evidence_delta": 0}),
            "google_upload": cloud}
        index = {"schema": "mission-knowledge-index/v1", "mission": k.MISSION, "entries": [
            {"role": "native_approval", "path": "old/approval.json", "sha256": "a" * 64, "recorded_at": AT},
            {"role": "mac_mirror", "path": "old/mac.json", "sha256": "b" * 64, "recorded_at": AT}] + [
            {"role": role, "path": k.PRIOR + "/" + name, "sha256": "c" * 64, "recorded_at": AT} for role, name in k.ROLES.items()]}
        self.index_ref = put("knowledge/delivery-checkpoint.json", index)
        self.before = (self.root / self.index_ref["path"]).read_bytes()
        self.request = {"schema": "qf_operating_knowledge_request_v1", "mission": k.MISSION, "recorded_at": AT,
            "index_before_sha256": self.index_ref["sha256"], "records": records, "frozen_receipt": frozen,
            "uploaded_content": content, "google_readback_content": readback, "native_preflight": native}
        self.writes = 0
        def atomic(path, obj):
            self.writes += 1
            path.write_bytes(k.encode(obj))
        self.writer = SimpleNamespace(INDEX=self.root / self.index_ref["path"],
            LOCK=self.root / "knowledge/runtime/delivery-checkpoint.lock",
            atomic_json=atomic, validate_entry=lambda entry: None)
        self.observer = Mock(side_effect=self.project)

    def project(self):
        index = k.parse(self.writer.INDEX.read_bytes())
        meta = {"schema": "quant-knowledge-publication/v1", "mission": k.MISSION, "canonical": False, "revision": 5}
        body = k.HEADER + json.dumps(meta).encode() + b" -->\n# Synthetic\n\n" + k.SECTION + b"\n"
        for entry in index["entries"]:
            body += (entry["path"] + " " + entry["sha256"] + "\n").encode()
        (self.root / "knowledge/latest_handoff.md").write_bytes(body)
        return {"status": "UPDATED", "readback_verified": True, "canonical": False, "revision": 5, "sha256": k.sha(body)}

    def apply(self, fault=lambda _: None):
        return k.advance_index(self.root, self.request, self.writer, self.observer, lambda: AT, fault)

    def mutate_ref(self, key, mutate):
        ref = self.request["records"][key]
        body = k.parse(k.reference(self.root, ref))
        mutate(body)
        self.request["records"][key] = self.put(ref["path"], body)

    def test_plan_is_read_only_and_receipts_are_separate(self):
        outputs = k.build_records(self.root, self.request)
        self.assertEqual(set(outputs), set(k.ROLES.values()))
        self.assertFalse((self.root / k.TARGET).exists())
        cloud = k.parse(outputs["cloud-reference.json"])
        self.assertTrue(cloud["session_upload_verified"])
        self.assertFalse(cloud["unattended_hub_publication"])

    def test_existing_index_roles_cas_and_old_copy_preserved(self):
        result = self.apply()
        self.assertEqual(result["status"], "INDEX_AND_HUB_PROJECTION_READBACK")
        self.assertEqual((self.root / k.TARGET / "index-preimage.json").read_bytes(), self.before)
        after = k.parse(self.writer.INDEX.read_bytes())["entries"]
        self.assertEqual(after[:2], k.parse(self.before)["entries"][:2])
        self.assertTrue(all(e["path"].startswith(k.TARGET) for e in after[2:]))
        self.assertEqual(self.writes, 1)

    def test_index_cas_conflict_creates_no_target(self):
        self.writer.INDEX.write_bytes(self.before + b" ")
        with self.assertRaisesRegex(k.Error, "INDEX_CAS_CONFLICT"):
            self.apply()
        self.assertFalse((self.root / k.TARGET).exists())

    def test_duplicate_role_rejects(self):
        obj = k.parse(self.before)
        obj["entries"].append(obj["entries"][0])
        with self.assertRaisesRegex(k.Error, "DUPLICATE_INDEX_ROLE"):
            k.index_target(k.encode(obj), k.build_records(self.root, self.request), AT)

    def test_wrong_prior_role_rejects(self):
        obj = k.parse(self.before)
        obj["entries"][-1]["path"] = "different/cloud.json"
        with self.assertRaisesRegex(k.Error, "PRIOR_ROLE_CHANGED"):
            k.index_target(k.encode(obj), k.build_records(self.root, self.request), AT)

    def test_restart_after_index_commit_does_not_rewrite(self):
        def interrupt(stage):
            if stage == "after_index":
                raise RuntimeError("injected crash")
        with self.assertRaisesRegex(RuntimeError, "injected"):
            self.apply(interrupt)
        self.assertEqual(self.apply()["status"], "INDEX_AND_HUB_PROJECTION_READBACK")
        self.assertEqual(self.writes, 1)

    def test_observer_failure_retained_and_retry_reuses_index(self):
        self.observer.side_effect = RuntimeError("synthetic observer failed")
        first = self.apply()
        self.assertEqual(first["status"], "INDEX_COMMITTED_PROJECTION_PENDING")
        self.assertEqual(len(list((self.root / k.TARGET).glob("projection-attempt-*.json"))), 1)
        self.observer.side_effect = self.project
        self.assertEqual(self.apply()["status"], "INDEX_AND_HUB_PROJECTION_READBACK")
        self.assertEqual(self.writes, 1)

    def test_completed_replay_does_not_reinvoke_observer(self):
        self.apply()
        self.assertEqual(self.apply()["invocation"], "DEDUP_NOOP_PREVIOUS_PUBLICATION")
        self.assertEqual(self.observer.call_count, 1)
        self.assertEqual(self.writes, 1)

    def test_changed_owned_record_cannot_silently_overwrite(self):
        self.apply()
        (self.root / k.TARGET / "coordination.json").write_bytes(b"{}")
        with self.assertRaisesRegex(k.Error, "IMMUTABLE_RECORD_CONFLICT"):
            self.apply()

    def test_wrong_frozen_hash_rejects(self):
        (self.root / "frozen/manifest.json").write_bytes(b"{}")
        with self.assertRaisesRegex(k.Error, "HASH_MISMATCH"):
            self.apply()

    def test_false_cloud_readback_claim_rejects(self):
        self.mutate_ref("google_upload", lambda d: d.update(full_utf8_readback=False))
        with self.assertRaisesRegex(k.Error, "SESSION_UPLOAD_READBACK_MISMATCH"):
            self.apply()

    def test_cloud_wrong_content_rejects(self):
        self.request["google_readback_content"] = self.put("readback.txt", b"different content")
        with self.assertRaisesRegex(k.Error, "SESSION_UPLOAD_READBACK_MISMATCH"):
            self.apply()

    def test_changed_native_grant_requires_reconciliation_not_false_gap(self):
        self.request["native_preflight"] = self.put("preflight.json", {"background_auth_verified": True, "status": "READY"})
        with self.assertRaisesRegex(k.Error, "NATIVE_AUTH_CHANGED"):
            self.apply()

    def test_acceptance_never_created_by_publication(self):
        self.mutate_ref("coordination", lambda d: d.update(canonical_acceptance=True))
        with self.assertRaisesRegex(k.Error, "FROZEN_PENDING_COORDINATION"):
            self.apply()

    def mac_inputs(self):
        publication = self.apply()
        hub = (self.root / "knowledge/latest_handoff.md").read_bytes()
        footer = k.FOOTER + b"\nsynthetic deterministic reconciliation\n"
        note = ("<!-- managed quant handoff mirror: " + k.MISSION + " -->\n> Mirror preface\n\n").encode() + hub + footer
        state = {"mission": k.MISSION, "entry_sha256": k.sha(note), "remote_sha256": k.sha(hub), "remote_revision": 5}
        last = {"hub_sync_verified": True, "status": "UPDATED", "checked_at": "2026-09-13T05:15:00Z", "remote_sha256": k.sha(hub), "remote_revision": 5}
        return publication, hub, note, state, last, footer

    def test_mac_owned_section_and_footer_not_whole_MD_equality(self):
        args = self.mac_inputs()
        self.assertNotEqual(args[1], args[2])
        self.assertEqual(k.verify_mac(*args)["status"], "VERIFIED_OWNED_SECTION_AND_FOOTER")

    def unchanged_mac_inputs(self):
        args = self.mac_inputs()
        args[4].update(status="UNCHANGED", transferred_bytes=0)
        args[4].pop("remote_sha256")
        args[4].pop("remote_revision")
        args[3]["last_verified_check"] = "2026-09-13T05:15:02Z"
        return args

    def test_original_unchanged_receipt_uses_verified_checkpoint(self):
        args = self.unchanged_mac_inputs()
        self.assertEqual(k.verify_mac(*args)["status"], "VERIFIED_OWNED_SECTION_AND_FOOTER")

    def test_unchanged_stale_checkpoint_fails(self):
        args = self.unchanged_mac_inputs()
        args[3]["last_verified_check"] = "2026-09-13T05:14:59Z"
        with self.assertRaisesRegex(k.Error, "UNCHANGED_CHECKPOINT_PROOF"):
            k.verify_mac(*args)

    def test_unchanged_conflicting_optional_hash_fails(self):
        args = self.unchanged_mac_inputs()
        args[4]["remote_sha256"] = "0" * 64
        with self.assertRaisesRegex(k.Error, "MAC_SOURCE_IDENTITY"):
            k.verify_mac(*args)

    def test_unchanged_cannot_claim_content_transfer(self):
        args = self.unchanged_mac_inputs()
        args[4]["transferred_bytes"] = 9
        with self.assertRaisesRegex(k.Error, "UNCHANGED_CHECKPOINT_PROOF"):
            k.verify_mac(*args)

    def test_unchanged_changed_checkpoint_hash_fails(self):
        args = self.unchanged_mac_inputs()
        args[3]["remote_sha256"] = "0" * 64
        with self.assertRaisesRegex(k.Error, "MAC_SOURCE_IDENTITY"):
            k.verify_mac(*args)

    def test_mac_earlier_than_hub_publication_is_not_completion(self):
        args = self.mac_inputs()
        args[4]["checked_at"] = "2026-09-13T04:59:59Z"
        with self.assertRaisesRegex(k.Error, "PREDATES_PUBLICATION"):
            k.verify_mac(*args)

    def test_mac_valid_unowned_hub_change_does_not_false_conflict(self):
        args = list(self.mac_inputs())
        args[1] = args[1].replace(b"# Synthetic", b"# Another valid later runtime title")
        self.assertEqual(k.verify_mac(*args)["status"], "VERIFIED_OWNED_SECTION_AND_FOOTER")

    def test_mac_changed_owned_section_fails(self):
        args = list(self.mac_inputs())
        args[1] = args[1].replace(k.TARGET.encode(), b"other-target")
        with self.assertRaisesRegex(k.Error, "OWNED_SECTION_MISMATCH"):
            k.verify_mac(*args)

    def test_mac_modified_entry_fails(self):
        args = list(self.mac_inputs())
        args[2] += b"untracked"
        with self.assertRaisesRegex(k.Error, "MANAGED_ENTRY_HASH"):
            k.verify_mac(*args)

    def test_mac_wrong_reconciliation_footer_fails(self):
        args = list(self.mac_inputs())
        args[5] += b"wrong"
        with self.assertRaisesRegex(k.Error, "FOOTER_RECONSTRUCTION"):
            k.verify_mac(*args)

    def test_duplicate_owned_section_rejects(self):
        with self.assertRaisesRegex(k.Error, "OWNED_SECTION_NOT_UNIQUE"):
            k.owned_section(k.SECTION + b"\none\n" + k.SECTION + b"\ntwo\n")

    def test_final_receipt_keeps_four_destinations_and_acceptance_separate(self):
        args = self.mac_inputs()
        mac = k.verify_mac(*args)
        refs = {"hub_publication": self.put("hub-receipt.json", args[0]),
                "mac_readback": self.put("mac-receipt.json", mac),
                "google_summary_receipt": self.put("summary-receipt.json", {"full_utf8_readback": True,
                    "sha256": k.sha(args[1]), "revision": 5, "file_id": "synthetic-summary"}),
                "google_summary_content": self.put("summary-readback.md", args[1])}
        result = k.finalize_receipts(self.root, refs, "2026-09-13T05:16:00Z")
        self.assertFalse(result["Google_unattended"]["verified"])
        self.assertEqual(result["acceptance"], "PENDING_NO_BUILDER_ACCEPTANCE_CREATED")
        self.assertEqual(result["Mac_actual_owned_readback"], refs["mac_readback"])
        self.assertEqual(k.finalize_receipts(self.root, refs, "2026-09-13T05:16:00Z"), result)

    def test_final_receipt_rejects_google_owned_section_mismatch(self):
        args = self.mac_inputs()
        content = args[1].replace(k.TARGET.encode(), b"wrong-target")
        refs = {"hub_publication": self.put("hub-receipt.json", args[0]),
                "mac_readback": self.put("mac-receipt.json", k.verify_mac(*args)),
                "google_summary_receipt": self.put("summary-receipt.json", {"full_utf8_readback": True,
                    "sha256": k.sha(content), "revision": 5, "file_id": "synthetic-summary"}),
                "google_summary_content": self.put("summary-readback.md", content)}
        with self.assertRaisesRegex(k.Error, "DESTINATION_OWNED_SCOPE_MISMATCH"):
            k.finalize_receipts(self.root, refs, "2026-09-13T05:16:00Z")


if __name__ == "__main__":
    unittest.main(verbosity=2)
