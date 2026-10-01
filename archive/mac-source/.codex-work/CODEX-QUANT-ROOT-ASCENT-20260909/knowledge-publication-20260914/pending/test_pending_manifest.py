"""Offline exact nested inventory, safety hold and replay tests; no publication."""
from datetime import datetime, timezone
import ast
from contextlib import nullcontext
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

import pending_manifest as pm

H = Path(__file__).resolve().parent
SOURCE = H.parent / "intake/OWNER_PACKAGE.zip"
TARGET = H.parent / "publication/target-folders.json"


def build(raw):
    return pm.inventory(raw, TARGET.read_bytes())


def packed(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


class InventoryCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = SOURCE.read_bytes()
        cls.parent_hash = pm.sha(cls.raw)
        cls.output = build(cls.raw)

    def outer(self):
        return pm.archive(self.raw)

    def alter_top(self, fn):
        entries = self.outer()
        meta = pm.parse(entries[pm.OUTER_MANIFEST])
        fn(meta, entries)
        entries[pm.OUTER_MANIFEST] = pm.encoded(meta)
        return packed(entries)

    def alter_history(self, fn):
        def change(meta, entries):
            nested = meta["previous_archive"]
            members = pm.archive(entries[nested["archive_member"]])
            old = pm.parse(members[pm.INNER_MANIFEST])
            fn(old, members)
            members[pm.INNER_MANIFEST] = pm.encoded(old)
            payload = packed(members)
            entries[nested["archive_member"]] = payload
            nested.update(sha256=pm.sha(payload), bytes=len(payload))
        return self.alter_top(change)

    def test_exact_original16_hashes_19_members(self):
        self.assertEqual(self.output["counts"], {"outer_members": 8, "nested_members": 11,
            "declared_payloads_verified": 16, "nested_payloads_verified": 10,
            "direct_rejections_reported": 1})
        self.assertEqual(len(self.output["archive_member_inventory"]), 19)
        for item in self.output["pending_transfer_items"]:
            self.assertEqual(item["sha256"], item["manifest_reference"]["declared_sha256"])
            self.assertEqual(item["bytes"], item["manifest_reference"]["declared_bytes"])

    def test_original_rejected_probe_exact_not_report_substitute(self):
        row = next(x for x in self.output["pending_transfer_items"] if x["direct_safety_rejection_reported"])
        self.assertEqual(row["item"], "Google发布故障_本轮核查.md")
        self.assertEqual(row["bytes"], 2331)
        self.assertEqual(row["sha256"], "df943727895229ad4403c4c06ef15d0c0c87097c2d5d2f78f1665fc534139af9")
        self.assertEqual(row["declared_payload_record_id"], "QF-20260914-PUBLICATION-DIAGNOSIS-R1")
        self.assertEqual(row["status"], "PENDING_SAFETY_REVIEW")

    def test_history_and_containers_cannot_escape_hold(self):
        for row in self.output["pending_transfer_items"]:
            self.assertFalse(row["transfer_allowed"])
            self.assertFalse(row["task_execute_allowed"])
            self.assertFalse(row["canonical"])
            self.assertFalse(row["verified_03"])
            self.assertEqual(row["target_folder_id"], self.output["observed_layer_targets"][row["knowledge_layer"]]["id"])
            self.assertFalse(row["target_metadata"]["write_authorized"])
            if row["historical"]:
                self.assertEqual(row["status"], "PENDING_SAFETY_REVIEW")
            for receipt in row["destination_receipts"].values():
                self.assertFalse(receipt["readback_verified"])
                self.assertFalse(receipt["uploaded"])
        self.assertEqual(self.output["historical_archive"]["status"], "PENDING_SAFETY_REVIEW")

    def test_reported_success_cannot_upgrade_historical_hold(self):
        def mutate(old, members):
            for row in old["files"]:
                row.update(state="UPLOADED_VERIFIED", google_file_id="forged_id")
        result = build(self.alter_history(mutate))
        self.assertTrue(all(x["status"] == "PENDING_SAFETY_REVIEW" for x in result["pending_transfer_items"] if x["historical"]))
        self.assertTrue(all(not x["transfer_allowed"] for x in result["pending_transfer_items"]))

    def test_no_verified03_and_preserve_reconstruction_scope(self):
        with self.assertRaisesRegex(pm.Refused, "UNVERIFIED_LAYER_REJECTED"):
            build(self.alter_top(lambda meta, _: meta["files"][0].update(knowledge_layer="03")))
        reconstructed = [x for x in self.output["pending_transfer_items"] if "重建" in x["item"]]
        self.assertEqual(len(reconstructed), 1)
        self.assertEqual(reconstructed[0]["source_fidelity"], "VISIBLE_CHAT_RECONSTRUCTION_NOT_MISSING_ORIGINAL")
        summary = next(x for x in self.output["pending_transfer_items"] if "非全文" in x["item"])
        self.assertEqual(summary["source_fidelity"], "SUMMARY_NOT_FULLTEXT")
        self.assertEqual(summary["knowledge_layer"], "01")

    def test_wrong_payload_hash_and_size_refused(self):
        for field, value in (("sha256", "0"*64), ("bytes", 2947), ("bytes", True)):
            with self.subTest(field=field, value=value), self.assertRaises(pm.Refused):
                build(self.alter_top(lambda meta, _: meta["files"][0].update({field:value})))

    def test_wrong_nested_hash_and_nested_payload_refused(self):
        with self.assertRaisesRegex(pm.Refused, "NESTED_SHA256_MISMATCH"):
            build(self.alter_top(lambda meta, _: meta["previous_archive"].update(sha256="0"*64)))
        with self.assertRaisesRegex(pm.Refused, "DECLARED_SHA256_MISMATCH"):
            build(self.alter_history(lambda old, _: old["files"][0].update(sha256="0"*64)))

    def test_unknown_or_recursive_receipt_not_invented_as_upload(self):
        entries = self.outer()
        entries["receipt_backup.json"] = b"{}"
        with self.assertRaisesRegex(pm.Refused, "UNLISTED_OUTER_MEMBER"):
            build(packed(entries))
        self.assertTrue(all(x["item"] not in (pm.OUTER_MANIFEST, pm.INNER_MANIFEST)
                            for x in self.output["pending_transfer_items"]))
        self.assertFalse(self.output["reconciliation"]["new_queue"])

    def test_same_record_rename_does_not_change_item_identity(self):
        original = next(x for x in self.output["pending_transfer_items"] if not x["historical"] and x["item"].startswith("00_"))
        def rename(meta, entries):
            row = next(x for x in meta["files"] if x["name"] == original["item"])
            name = row["name"]
            row["name"] = "renamed.txt"
            entries["renamed.txt"] = entries.pop(name)
        changed = next(x for x in build(self.alter_top(rename))["pending_transfer_items"] if x["item"] == "renamed.txt")
        self.assertEqual(changed["item_id"], original["item_id"])
        self.assertFalse(changed["transfer_allowed"])

    def test_historical_rename_requires_review_no_bypass(self):
        def rename(meta, entries):
            row = next(x for x in meta["files"] if x["state"] == "UPLOAD_BLOCKED_OPENAI_SAFETY")
            entries["rename-to-bypass.md"] = entries.pop(row["name"])
            row["name"] = "rename-to-bypass.md"
        with self.assertRaisesRegex(pm.Refused, "HISTORICAL_ROLE_REVIEW_REQUIRED"):
            build(self.alter_history(rename))

    def test_duplicate_manifest_key_and_row_refused(self):
        with self.assertRaisesRegex(pm.Refused, "DUPLICATE_JSON_KEY"):
            pm.parse(b'{"files":[],"files":[]}')
        with self.assertRaisesRegex(pm.Refused, "MANIFEST_MEMBER"):
            build(self.alter_top(lambda meta, _: meta["files"].append(meta["files"][0])))

    def test_zip_paths_and_case_alias_refused(self):
        for name in ("../escape", "/absolute", "a/../b", "C:/file", "a\\b", "a//b", "a/./b", "x\x01"):
            with self.subTest(name=name), self.assertRaisesRegex(pm.Refused, "UNSAFE_MEMBER_PATH"):
                pm.archive(packed({name: b"x"}))
        with self.assertRaisesRegex(pm.Refused, "DUPLICATE_MEMBER"):
            pm.archive(packed({"X.md": b"a", "x.md": b"b"}))

    def test_zip_symlink_badcrc_and_bounds(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            info = zipfile.ZipInfo("link")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, "target")
        with self.assertRaisesRegex(pm.Refused, "NONREGULAR_MEMBER"):
            pm.archive(stream.getvalue())
        with patch.object(pm, "MAX_MEMBERS", 1), self.assertRaisesRegex(pm.Refused, "MEMBER_COUNT"):
            pm.archive(self.raw)
        with patch.object(pm, "MAX_EXPANDED", 10), self.assertRaisesRegex(pm.Refused, "EXPANDED_SIZE"):
            pm.archive(self.raw)
        with self.assertRaisesRegex(pm.Refused, "ARCHIVE_INTEGRITY"):
            pm.archive(b"not a zip")

    def test_replay_deterministic_and_no_raw_document_export(self):
        self.assertEqual(pm.encoded(self.output), pm.encoded(build(self.raw)))
        data = pm.encoded(self.output)
        for body in self.outer().values():
            self.assertNotIn(body, data)
        self.assertEqual(pm.sha(SOURCE.read_bytes()), self.parent_hash)

    def test_actual_current_contract_rejects_inventory_and_raw_manifest(self):
        capture = pm.parse(next(H.glob("queue-source-*.json")).read_bytes())
        source = next(x for x in capture["sources"] if x["path"].endswith("/contract.py"))
        self.assertEqual(pm.sha(source["text"].encode()), source["sha256"])
        namespace = {}
        exec(compile(source["text"], "<captured-current-publication-contract>", "exec"), namespace)
        with tempfile.TemporaryDirectory(dir=H) as temporary:
            path = Path(temporary) / "publication.json"
            for raw in (pm.encoded(self.output), self.outer()[pm.OUTER_MANIFEST]):
                path.write_bytes(raw)
                with self.assertRaisesRegex(namespace["ContractError"], "PUBLICATION_METADATA_REJECTED"):
                    namespace["load_projection"](path)

    def test_observed_targets_bound_readonly_and_order_independent(self):
        raw = TARGET.read_bytes()
        roles = pm.target_map(raw)
        self.assertEqual(roles["01"]["id"], "1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn")
        self.assertEqual(roles["02"]["id"], "17jFIozKhiVIXxWYSRilLgm3u4XEbOSSQ")
        self.assertEqual(roles["03"]["id"], "1EltGurrkfrV95axJbIlGNYfgkLsPGf1m")
        self.assertTrue(all(r["source_receipt_sha256"] == pm.sha(raw) for r in roles.values()))
        self.assertTrue(all(not r["write_authorized"] for r in roles.values()))
        self.assertTrue(all(not r["parent_chain_proven_by_this_receipt"] for r in roles.values()))
        reordered = pm.parse(raw)
        reordered["folders"].reverse()
        self.assertEqual({k:v["id"] for k,v in pm.target_map(pm.encoded(reordered)).items()},
                         {k:v["id"] for k,v in roles.items()})
        self.assertFalse(self.output["verified_03_promotion_authorized"])
        self.assertTrue(all(x["knowledge_layer"] != "03" for x in self.output["pending_transfer_items"]))
        self.assertTrue(all(not x["authorship"]["authenticated"] for x in self.output["pending_transfer_items"]))

    def test_wrong_project_missing_duplicate_roles_and_ids_fail_closed(self):
        for change in (
            lambda x: x.update(project_id="foreign"),
            lambda x: x["folders"].pop(),
            lambda x: x["folders"][0].update(title=x["folders"][1]["title"]),
            lambda x: x["folders"][0].update(id=x["folders"][1]["id"], url=x["folders"][1]["url"]),
            lambda x: x["folders"][0].update(mime_type="text/plain"),
        ):
            meta = pm.parse(TARGET.read_bytes())
            change(meta)
            with self.assertRaises(pm.Refused):
                pm.inventory(self.raw, pm.encoded(meta))

    def test_read_metadata_cannot_self_grant_upload_or_promotion(self):
        meta = pm.parse(TARGET.read_bytes())
        meta["publication_authorized_by_read"] = True
        with self.assertRaisesRegex(pm.Refused, "READ_RECEIPT_NOT_WRITE_AUTHORITY"):
            pm.inventory(self.raw, pm.encoded(meta))
        self.assertFalse(self.output["transfer_allowed"])

    def test_actual_consumer_missing_auth_does_not_read_or_upload_payload(self):
        capture = pm.parse(next(H.glob("queue-source-*.json")).read_bytes())
        source = next(x for x in capture["sources"] if x["path"].endswith("/consumer.py"))
        self.assertEqual(pm.sha(source["text"].encode()), source["sha256"])
        node = next(x for x in ast.parse(source["text"]).body if isinstance(x, ast.FunctionDef) and x.name == "tick")
        def forbidden(*args, **kwargs):
            self.fail("no source read/API factory may run before missing-auth wait")
        saved = []
        namespace = {"time": types.SimpleNamespace(time=lambda: 123), "json": json,
            "MISSION": pm.MISSION, "STATE": Path("unused"), "MANIFEST": Path("unused"),
            "credential_generation": lambda: None, "ContractError": pm.Refused,
            "publisher": types.SimpleNamespace(writer=lambda _: nullcontext(), NativePublicationDrive=forbidden),
            "bounded_read": forbidden, "load_projection": forbidden,
            "write_json": lambda path, value: saved.append(value)}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<captured-current-consumer-tick>", "exec"), namespace)
        with tempfile.TemporaryDirectory(dir=H) as temporary:
            result = namespace["tick"](directory=Path(temporary), now=123)
        self.assertEqual(result["status"], "WAIT_GOOGLE_OFFLINE_GRANT")
        self.assertEqual(result["attempts"], 0)
        self.assertEqual(result["next_check_at"], 723)
        self.assertFalse(result["readback_verified"])
        self.assertFalse(result["published"])
        self.assertEqual(saved, [result])


def audit(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
        raise AssertionError("no network or subprocess in local inventory tests")
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).resolve()
        flags = args[2]
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC):
            if not path.is_relative_to(H):
                raise AssertionError("no writes outside pending")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.addaudithook(audit)
    before = pm.sha(SOURCE.read_bytes())
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(InventoryCases))
    stable = before == pm.sha(SOURCE.read_bytes())
    rid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    report = {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "status": "PASS" if result.wasSuccessful() and stable else "FAIL",
              "source_archive_unchanged": stable, "source_archive_sha256": before,
              "adapter_sha256": pm.sha(Path(pm.__file__).read_bytes()),
              "tests_sha256": pm.sha(Path(__file__).read_bytes()),
              "captured_current_sources_sha256": pm.sha(next(H.glob("queue-source-*.json")).read_bytes()),
              "target_metadata_sha256": pm.sha(TARGET.read_bytes()),
              "network_calls": 0, "production_writes": 0, "economic_execution": False,
              "output": output.getvalue()}
    with (H / ("tests-" + rid + ".json")).open("xb") as f:
        f.write(pm.encoded(report))
    print(output.getvalue())
    raise SystemExit(0 if report["status"] == "PASS" else 1)
