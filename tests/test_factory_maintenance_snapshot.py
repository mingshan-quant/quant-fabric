"""Isolated fixed-snapshot tests; fixtures stay inside the authorized evidence dir."""

import base64
import copy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime/worker"))
import deepseek_harness_canary as harness
import qf_factory_maintenance_snapshot as snapshot
import qf_harness_maintenance as guarded
import qf_worker_lifecycle as custody

WINDOWS_PATH = guarded._windows_path
NATIVE_WORK = WINDOWS_PATH(str(snapshot.WORK))
NATIVE_ROOTS = tuple(WINDOWS_PATH(str(p)) for p in snapshot.ROOTS)
NATIVE_TOKEN_READER = getattr(snapshot, "_native_system_sid", None)
EVIDENCE_DIR = (Path(__file__).resolve().parents[2].parent /
                "freqtrade-upgrade-capacity-20261007/factory-maintenance-snapshot-r4-nativereturn")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=EVIDENCE_DIR)
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.work = self.base / "work"
        self.package = self.work / "worker_releases/Vfixture"
        self.package.mkdir(parents=True)
        self.roots = (self.base / "maintenance", self.base / "handoff")
        for root in self.roots:
            root.mkdir()
        self.worker = SimpleNamespace(node_id="local-01", work_dir=self.work,
            _runtime_source_hash=custody._sha(b"worker fixture"), _runtime_instance_id="generation-fixture",
            config={"current_task": snapshot.TASK_ID}, _current_claim_context={
                "task_id": snapshot.TASK_ID, "claim_id": "claim-fixture", "lease_token": "PRIVATE_CLAIM_FIXTURE",
                "worker_generation": "generation-fixture"})
        self.params = {"maintenance_contract": snapshot.CONTRACT, "read_only": True,
            "no_model_call": True, "research_only": True, "trading_forbidden": True,
            "live_forbidden": True, "deploy_forbidden": True}
        self.manifest = {"source_hash": self.worker._runtime_source_hash, "package_hash": "a" * 64,
            "factory_maintenance_snapshot": copy.deepcopy(snapshot.SCOPE), "files": []}
        for name in snapshot.SOURCES:
            raw = b"worker fixture" if name == "local_worker_client.py" else b"bound source fixture"
            (self.package / name).write_bytes(raw)
            self.manifest["files"].append({"path": name, "sha256": custody._sha(raw), "size_bytes": len(raw)})
        self.pointer = {"node_id": "local-01", "release_dir": str(self.package),
            "source_hash": self.worker._runtime_source_hash, "package_hash": "a" * 64}
        self.bind()
        patches = [mock.patch.object(snapshot, "WORK", self.work), mock.patch.object(snapshot, "ROOTS", self.roots),
            mock.patch.object(snapshot, "__file__", str(self.package / "qf_factory_maintenance_snapshot.py")),
            mock.patch.object(custody, "__file__", str(self.package / "qf_worker_lifecycle.py")),
            mock.patch.object(guarded, "__file__", str(self.package / "qf_harness_maintenance.py")),
            mock.patch.object(harness, "__file__", str(self.package / "deepseek_harness_canary.py")),
            mock.patch.object(snapshot.platform, "system", return_value="Windows"),
            mock.patch.object(guarded, "_windows_path", side_effect=self.native),
            mock.patch.object(harness, "_is_system_process", return_value=True),
            mock.patch.object(snapshot, "_native_system_sid", return_value="S-1-5-18", create=True),
            mock.patch.object(harness.subprocess, "Popen", side_effect=AssertionError("process forbidden")),
            mock.patch.object(harness.urllib.request, "urlopen", side_effect=AssertionError("network forbidden"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def native(self, value):
        for actual, native in ((self.work, NATIVE_WORK), *zip(self.roots, NATIVE_ROOTS)):
            if isinstance(value, str) and (value == str(actual) or value.startswith(str(actual) + os.sep)):
                return native.joinpath(*Path(value).relative_to(actual).parts)
        return WINDOWS_PATH(value)

    def bind(self):
        identity = custody._sha(json.dumps(self.manifest, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode())
        self.pointer.update(manifest_identity_hash=identity, task_pinned_manifest_identity_hash=identity)
        (self.work / "active_worker_release.json").write_bytes(custody._encoded(self.pointer))
        (self.package / "worker_release_manifest.json").write_bytes(custody._encoded(self.manifest))

    def run_task(self, task_id=snapshot.TASK_ID):
        result = snapshot.run_snapshot(task_id, self.params, worker=self.worker)
        self.assertNotIn("PRIVATE_CLAIM_FIXTURE", json.dumps(result))
        self.assertFalse(result["legacy_fallthrough_allowed"])
        self.assertFalse(result["own_files_created"])
        return result

    def reasons(self, result):
        return {g["reason"] for g in result["coverage"]["gaps"]}

    def test_new_fixed_scope_not_old_recon_scope(self):
        self.assertNotEqual(snapshot.TASK_ID, guarded.TASK_ID)
        self.assertNotEqual(snapshot.SCOPE, guarded.SCOPE)
        self.assertEqual(tuple(snapshot.SCOPE["roots"]), tuple(str(p) for p in NATIVE_ROOTS))
        self.assertIn("qf_factory_maintenance_snapshot.py", snapshot.SOURCES)

    def test_fixed003_v3_rejects_completed001_002_and_old_scope_before_read(self):
        self.assertEqual(snapshot.TASK_ID, "qf-factory-integration-20261008-b-snapshot-003")
        self.assertEqual(snapshot.CONTRACT, "qf-factory-maintenance-snapshot-20261009-v3")
        self.assertEqual(snapshot.SCOPE["validation_revision"], "r5-metadata-before-body-custody")
        self.assertEqual(snapshot.PAGE_SIZE, 64)
        with mock.patch.object(custody, "_read", side_effect=AssertionError("old task must not read")):
            for suffix in ("001", "002"):
                with self.subTest(old_task=suffix):
                    self.assertEqual(self.run_task("qf-factory-integration-20261008-b-snapshot-" + suffix)["failure_reason"],
                                     "fixed_task_required")
            for revision in ("v1", "v2"):
                with self.subTest(old_contract=revision):
                    self.params["maintenance_contract"] = "qf-factory-maintenance-snapshot-20261008-" + revision
                    self.assertEqual(self.run_task()["failure_reason"], "fixed_params_required")

    def test_unknown_long_task_filenames_remain_metadata_held_not_missing(self):
        names = ("qf-ft-upgrade-capacity-20261007-harness-recon-001.json",
                 "qf-factory-integration-20261008-b-snapshot-001.json", "recon-snapshot-20261008.md")
        for name in names:
            (self.roots[0] / name).write_bytes(b'{"status":"observed"}\r\n' if name.endswith("json") else b"safe original\r\n")
        result = self.run_task()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["coverage"]["originals_returned"], 1)
        held = [row for row in result["discoveries"] if row["path"] == "[REDACTED]"]
        self.assertEqual(len(held), 2)
        self.assertTrue(all(not row["content_opened"] for row in held))
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertNotIn("MISSING", self.reasons(result))

    def test_safe_native_SOP_SCOPE_and_recon_hashes_return_exact_originals(self):
        hub = self.roots[0] / "hub-handoff"
        reports = self.roots[0] / "reports"
        hub.mkdir()
        reports.mkdir()
        originals = {}
        for name, directory in (("SOP.md", hub), ("SCOPE.md", hub), ("recon-snapshot.md", reports)):
            raw = (EVIDENCE_DIR / "safe-originals" / name).read_bytes()
            (directory / name).write_bytes(raw)
            originals[str((directory / name).relative_to(self.roots[0]))] = raw
        result = self.run_task()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["coverage"]["originals_returned"], 3)
        self.assertTrue(result["coverage"]["scope_complete"])
        for row in result["discoveries"]:
            if row["path"] in originals:
                raw = originals[row["path"]]
                self.assertEqual(row["original_text"].encode("utf-8"), raw)
                self.assertEqual(row["sha256"], custody._sha(raw))
                self.assertEqual(row["original_validation"], "REVIEWED_HASH_AND_SECRET_GUARD")

    def test_unknown_body_has_no_URI_path_or_identifier_format_exemption(self):
        raw = (b"task=qf-factory-integration-20261008-b-snapshot-002\r\n"
               b"worker_version=1.1.23.154\r\n"
               b"path=D:\\quant-fabric\\_maintenance\\20261008\\reports\\recon-snapshot.md\r\n"
               b"uri=https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view\r\n")
        (self.roots[0] / "current.md").write_bytes(raw)
        result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 0, result)
        self.assertEqual(result["discoveries"][0]["sha256"], custody._sha(raw))
        self.assertEqual(result["discoveries"][0]["content_hold_reason"], "opaque_encoded_content_redacted")

    def test_modified_known_source_is_unknown_and_secret_change_held(self):
        directory = self.roots[0] / "hub-handoff"
        directory.mkdir()
        path = directory / "SCOPE.md"
        safe = (EVIDENCE_DIR / "safe-originals/SCOPE.md").read_bytes()
        for secret in (b"pwd=x", b"cHdkPXg=", b'{"YXBpX2tleQ==":"SYNTHETIC_ONLY"}'):
            path.write_bytes(safe + b"\n" + secret)
            result = self.run_task()
            self.assertEqual(result["coverage"]["originals_returned"], 0)
            self.assertIn("CONTENT_REDACTED", self.reasons(result))
            self.assertFalse(result["coverage"]["scope_complete"])
        path.write_bytes(b"safe changed original\r\n")
        result = self.run_task()
        row = next(row for row in result["discoveries"] if row["path"].endswith("SCOPE.md"))
        self.assertEqual(row["original_validation"], "UNKNOWN_BYTES_VALIDATED")
        self.assertEqual(row["original_text"], "safe changed original\r\n")

    def test_reviewed_identity_never_bypasses_plain_or_encoded_secret_checks(self):
        for raw in (b"pwd=x", b"cHdkPXg=", b"cHdkPQ==", b"pwd%3Dx", b"\\x70wd=x",
                    b"YXBpX2tleQ==", b"-----BEGIN PRIVATE KEY-----\nSYNTHETIC_ONLY"):
            with self.subTest(raw=raw):
                with self.assertRaises(custody.CustodyError):
                    snapshot._safe_text(raw, reviewed=True)

    def test_syntax_wrapped_encoded_secret_payload_is_still_held(self):
        for raw in (b"https://example.com/cHdkPXg=", b"https://example.com/password%3Dx",
                    b"D:\\quant-fabric\\cHdkPXg=\\record.md",
                    b'{"note":"https://example.com/YXBpX2tleQ=="}'):
            with self.subTest(raw=raw):
                with self.assertRaises(custody.CustodyError):
                    snapshot._safe_text(raw)

    def test_native_hardlink_gaps_remain_with_safe_originals_available(self):
        raw = b"safe original\r\n"
        (self.roots[0] / "safe.md").write_bytes(raw)
        first = self.roots[1] / "SOP.md"
        first.write_bytes((EVIDENCE_DIR / "safe-originals/SOP.md").read_bytes())
        os.link(first, self.roots[1] / "SCOPE.md")
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["originals_returned"], 1)
        self.assertEqual(sum(g["reason"] == "hardlink_rejected" for g in result["coverage"]["gaps"]), 2)
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertEqual([row["original_text"] for row in result["discoveries"] if "original_text" in row],
                         [raw.decode()])

    def test_nested_URI_and_reviewed_encoded_secret_keys_still_fail_closed(self):
        for plain in (b"pwd=x", b"api_key=SYNTHETIC_ONLY", b"password=SYNTHETIC_ONLY"):
            encoded = base64.b64encode(base64.b64encode(plain))
            for raw in (b"https://example.com/" + encoded, b"D:\\quant-fabric\\" + encoded + b"\\record.md"):
                with self.subTest(raw=raw):
                    with self.assertRaises(custody.CustodyError):
                        snapshot._safe_text(raw)
                    with self.assertRaises(custody.CustodyError):
                        snapshot._safe_text(raw, reviewed=True)

    def test_URI_percent_layers_and_encoded_name_secret_are_not_metadata(self):
        for raw in (b"https://example.com/pwd%253Dx", b"https://example.com/pwd%25253Dx"):
            with self.assertRaises(custody.CustodyError):
                snapshot._safe_text(raw)
        path = self.roots[0] / "cHdkPXg=.txt"
        path.write_bytes(b"safe original")
        result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertEqual(result["discoveries"][0]["path"], "[REDACTED]")
        self.assertFalse(result["discoveries"][0]["content_opened"])

    def test_reviewed_hash_recognition_requires_fixed_root_path_size_and_sha(self):
        raw = (EVIDENCE_DIR / "safe-originals/SCOPE.md").read_bytes()
        for root, name in ((self.roots[1], "SCOPE.md"), (self.roots[0], "other.md")):
            path = root / name
            path.write_bytes(raw)
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        for row in result["discoveries"]:
            self.assertNotEqual(row.get("original_validation"), "REVIEWED_HASH_AND_SECRET_GUARD")

    def test_carver_precise_short_word_Mission_and_40hex_have_no_global_exemption(self):
        diagnosis = EVIDENCE_DIR.parent / "snapshot-native-diagnosis-b1"
        for name in ("SOP.md", "SCOPE.md", "recon-snapshot.md"):
            trace = json.loads((diagnosis / ("TOKEN_TRACE_" + name + ".json")).read_bytes())
            raw = (EVIDENCE_DIR / "safe-originals" / name).read_bytes()
            scan = snapshot.re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), raw.decode())
            selected = [trace["first_blocking_token"]]
            selected += [row for row in trace["blocking_tokens"] if row["token_characters"] == 40
                         and row["decoder"] == "HEX"][:1]
            for row in selected:
                left, right = row["scan_char_span"]
                token = scan[left:right].encode()
                self.assertEqual(custody._sha(token), row["token_sha256"])
                with self.subTest(document=name, token_sha256=row["token_sha256"]):
                    with self.assertRaises(custody.CustodyError):
                        snapshot._safe_text(token)

    def test_release_scope_profile_root_path_size_hash_are_not_caller_metadata(self):
        for field, value in (("root_id", 1), ("normalized_path", "elsewhere/sop.md"),
                             ("bytes", 1), ("sha256", "0" * 64), ("sha256", None)):
            self.manifest["factory_maintenance_snapshot"] = copy.deepcopy(snapshot.SCOPE)
            self.manifest["factory_maintenance_snapshot"]["public_artifact_profiles"][0][field] = value
            self.bind()
            self.assertEqual(self.run_task()["failure_reason"], "manifest_scope_required")
        self.manifest["factory_maintenance_snapshot"] = copy.deepcopy(snapshot.SCOPE)
        self.bind()
        self.params["reviewed"] = True
        with mock.patch.object(custody, "_read", side_effect=AssertionError("caller override must not read")):
            self.assertEqual(self.run_task()["failure_reason"], "fixed_params_required")

    def test_profile_opaque_exemption_scans_later_secret_and_encoded_JSON_keys(self):
        prefix = b"YWJjZGVm\n"
        for raw in (prefix + b"cHdkPXg=", prefix + b"pwd%3Dx", prefix + b"\\x70wd=x"):
            with self.assertRaises(custody.CustodyError):
                snapshot._safe_text(raw, reviewed=True)
        for raw in (b'{"note":"YWJjZGVm", "YXBpX2tleQ==":"SYNTHETIC_REVIEW_ONLY"}',
                    b'{"6170695f6b6579":"SYNTHETIC_REVIEW_ONLY"}',
                    b'{"pass\\u0077ord":"SYNTHETIC_REVIEW_ONLY"}'):
            with self.assertRaises(custody.CustodyError):
                snapshot._safe_json(raw, reviewed=True)

    def test_unknown_OFFICIAL_is_held_without_read_or_fabricated_original_identity(self):
        directory = self.roots[0] / "hub-handoff"
        directory.mkdir()
        path = directory / "OFFICIAL.json"
        path.write_bytes(b'{"unreviewed":"fixture-only"}')
        original = custody._read
        def forbidden(target, limit):
            self.assertNotEqual(target, path)
            return original(target, limit)
        with mock.patch.object(custody, "_read", side_effect=forbidden):
            result = self.run_task()
        row = next(row for row in result["discoveries"] if row["path"].endswith("OFFICIAL.json"))
        self.assertEqual(row["state"], "UNREVIEWED_BODY_HELD")
        self.assertFalse(row["content_opened"])
        self.assertNotIn("sha256", row)
        self.assertNotIn("original_text", row)
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertNotIn("MISSING", self.reasons(result))

    def test_original_bytes_sha_identity_and_no_writes_or_owner_proof(self):
        raw = b"# Owner QQ report\r\nNot accepted; says complete, not execution evidence.\r\n"
        (self.roots[0] / "report.md").write_bytes(raw)
        public = b'{"identity":"reviewed", "result_accepted":false}\r\n'
        (self.roots[1] / "receipt.json").write_bytes(public)
        before = {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        result = self.run_task()
        self.assertTrue(result["status_ok"], result)
        self.assertTrue(result["coverage"]["scope_complete"])
        self.assertEqual(result["coverage"]["originals_returned"], 2)
        self.assertEqual(result["process"]["token_sid"], "S-1-5-18")
        self.assertFalse(result["result_accepted"])
        self.assertFalse(result["owner_qq_report_is_execution_proof"])
        self.assertFalse(result["commands_executed"])
        self.assertFalse(result["network_used"])
        originals = {row["path"]: row for row in result["discoveries"]}
        self.assertEqual(originals["report.md"]["original_text"].encode(), raw)
        self.assertEqual(originals["report.md"]["sha256"], custody._sha(raw))
        self.assertEqual(originals["receipt.json"]["original_text"].encode(), public)
        self.assertEqual(originals["report.md"]["evidence_role"], "ORIGINAL_DOCUMENT_NOT_EXECUTION_PROOF")
        after = {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_empty_roots_are_observed_not_missing(self):
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual([r["state"] for r in result["roots"]], ["PRESENT", "PRESENT"])
        self.assertTrue(result["coverage"]["scope_complete"])

    def test_missing_vs_unreadable_fixed_roots(self):
        self.roots[0].rmdir()
        original = snapshot._directory
        def denied(path):
            if path == self.roots[1]:
                raise PermissionError("PRIVATE_ERROR_CONTENT")
            return original(path)
        with mock.patch.object(snapshot, "_directory", side_effect=denied):
            result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual([r["state"] for r in result["roots"]], ["MISSING", "UNREADABLE"])
        self.assertEqual(self.reasons(result), {"MISSING", "ACCESS_DENIED"})
        self.assertNotIn("PRIVATE_ERROR_CONTENT", json.dumps(result))
        self.assertFalse(result["coverage"]["scope_complete"])

    def test_unknown_contract_wrong_task_extra_params_fail_closed_before_io(self):
        cases = [{**self.params, "maintenance_contract": "unknown"},
                 {**self.params, "path": "D:\\elsewhere"}, {**self.params, "command": "anything"},
                 {k: v for k, v in self.params.items() if k != "read_only"}]
        with mock.patch.object(custody, "_read", side_effect=AssertionError("IO forbidden")):
            for params in cases:
                self.params = params
                self.assertEqual(self.run_task()["failure_reason"], "fixed_params_required")
        self.params = cases[0] | {"maintenance_contract": snapshot.CONTRACT}
        with mock.patch.object(custody, "_read", side_effect=AssertionError("IO forbidden")):
            self.assertEqual(self.run_task("old-recon-task")["failure_reason"], "fixed_task_required")

    def test_guard_booleans_must_be_literal_true(self):
        for key in set(self.params) - {"maintenance_contract"}:
            original = self.params[key]
            for value in (False, 1, "true", None):
                self.params[key] = value
                self.assertEqual(self.run_task()["failure_reason"], "true_guards_required")
            self.params[key] = original

    def test_native_worker_and_system_process_gates(self):
        with mock.patch.object(snapshot.platform, "system", return_value="Darwin"):
            self.assertEqual(self.run_task()["failure_reason"], "native_original_worker_required")
        self.worker.node_id = "local-02"
        self.assertEqual(self.run_task()["failure_reason"], "native_original_worker_required")
        self.worker.node_id = "local-01"
        with mock.patch.object(snapshot, "_native_system_sid", return_value=None):
            with mock.patch.object(snapshot.os, "scandir", side_effect=AssertionError("scan forbidden")):
                self.assertEqual(self.run_task()["failure_reason"], "system_token_required")

    def test_current_claim_and_generation_required(self):
        original = self.worker._current_claim_context.copy()
        for key in original:
            self.worker._current_claim_context = {k: v for k, v in original.items() if k != key}
            self.assertEqual(self.run_task()["failure_reason"], "current_claim_required")
        self.worker._current_claim_context = {**original, "worker_generation": "old"}
        self.assertEqual(self.run_task()["failure_reason"], "current_claim_required")
        self.worker._current_claim_context = original
        self.worker.config["current_task"] = guarded.TASK_ID
        self.assertEqual(self.run_task()["failure_reason"], "current_claim_required")

    def test_scope_missing_old_and_bool_integer_are_held(self):
        for value in (None, guarded.SCOPE, {**snapshot.SCOPE, "read_only": 1},
                      {**snapshot.SCOPE, "roots": ["D:\\other"]}):
            self.manifest["factory_maintenance_snapshot"] = value
            self.bind()
            self.assertEqual(self.run_task()["failure_reason"], "manifest_scope_required")

    def test_every_source_pin_tamper_is_held(self):
        for name in snapshot.SOURCES:
            path = self.package / name
            before = path.read_bytes()
            path.write_bytes(bytes([before[0] ^ 1]) + before[1:])
            self.assertEqual(self.run_task()["failure_reason"], "source_mismatch")
            path.write_bytes(before)

    def test_own_source_pin_missing_and_duplicate_manifest_name_held(self):
        original = copy.deepcopy(self.manifest["files"])
        self.manifest["files"] = [f for f in original if f["path"] != "qf_factory_maintenance_snapshot.py"]
        self.bind()
        self.assertEqual(self.run_task()["failure_reason"], "source_unbound")
        self.manifest["files"] = original + [{**original[0], "path": original[0]["path"].upper()}]
        self.bind()
        self.assertEqual(self.run_task()["failure_reason"], "source_unbound")

    def test_module_exact_source_location_and_original_work(self):
        with mock.patch.object(guarded, "__file__", str(self.package / "alias.py")):
            self.assertEqual(self.run_task()["failure_reason"], "source_mismatch")
        self.worker.work_dir = self.base / "wrong"
        self.assertFalse(self.run_task()["status_ok"])

    def test_activation_identity_runtime_hash_and_pinned_hash(self):
        for key in ("manifest_identity_hash", "task_pinned_manifest_identity_hash", "package_hash", "source_hash"):
            before = self.pointer[key]
            self.pointer[key] = "b" * 64
            (self.work / "active_worker_release.json").write_bytes(custody._encoded(self.pointer))
            self.assertEqual(self.run_task()["failure_reason"], "package_binding_required")
            self.pointer[key] = before
            self.bind()
        self.worker._runtime_source_hash = "c" * 64
        self.assertEqual(self.run_task()["failure_reason"], "package_binding_required")

    def test_claim_and_package_drift_withhold_originals(self):
        path = self.roots[0] / "record.md"
        path.write_bytes(b"must not be released on drift")
        original = custody._read
        for kind in ("claim", "pointer", "own_source"):
            self.bind()
            source = self.package / "qf_factory_maintenance_snapshot.py"
            source_before = source.read_bytes()
            def changed(target, limit):
                raw = original(target, limit)
                if target == path:
                    if kind == "claim":
                        self.worker._current_claim_context["claim_id"] = "other"
                    elif kind == "pointer":
                        (self.work / "active_worker_release.json").write_bytes(b"{}")
                    else:
                        source.write_bytes(b"x" * len(source_before))
                return raw
            with mock.patch.object(custody, "_read", side_effect=changed):
                result = self.run_task()
            self.assertFalse(result["status_ok"])
            self.assertEqual(result["discoveries"], [])
            self.assertFalse(result["coverage"]["scope_complete"])
            self.worker._current_claim_context["claim_id"] = "claim-fixture"
            source.write_bytes(source_before)

    def test_bounded_lazy_pages_global_budget_across_roots(self):
        for index in range(260):
            (self.roots[0] / f"row-{index:03d}.txt").write_bytes(b"safe original")
        (self.roots[1] / "not-reached.md").write_bytes(b"must be explicit gap")
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["entries_observed"], 256)
        self.assertEqual(len(result["pages"]), (256 + snapshot.PAGE_SIZE - 1) // snapshot.PAGE_SIZE)
        self.assertTrue(all(len(page["record_ids"]) <= 64 for page in result["pages"]))
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertIn("GLOBAL_ENTRY_LIMIT", self.reasons(result))
        self.assertIn("GLOBAL_ENTRY_LIMIT_EXHAUSTION_NOT_PROVEN", self.reasons(result))
        self.assertNotIn("not-reached.md", json.dumps(result))

    def test_exact_page_and_exact_global_limit_conservative_exhaustion(self):
        for index in range(snapshot.PAGE_SIZE):
            (self.roots[0] / f"row-{index}.txt").write_bytes(b"safe")
        result = self.run_task()
        self.assertTrue(result["coverage"]["scope_complete"])
        self.assertEqual(len(result["pages"]), 1)
        for index in range(snapshot.PAGE_SIZE, 256):
            (self.roots[0] / f"row-{index}.txt").write_bytes(b"safe")
        result = self.run_task()
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertIn("GLOBAL_ENTRY_LIMIT_EXHAUSTION_NOT_PROVEN", self.reasons(result))

    def test_two_directory_levels_only(self):
        deep = self.roots[0] / "level1/level2/level3"
        deep.mkdir(parents=True)
        (deep.parent / "allowed.md").write_bytes(b"depth two original")
        (deep / "forbidden.md").write_bytes(b"never reached")
        result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 1)
        self.assertTrue(all(page["depth"] <= 2 for page in result["pages"]))
        self.assertIn("DIRECTORY_DEPTH_LIMIT", self.reasons(result))
        self.assertNotIn("forbidden.md", json.dumps(result))

    def test_large_files_nontext_and_secret_names_never_opened(self):
        names = ("large.md", "prices.parquet", "credentials.json", ".env.txt", "access-token.txt",
                 "session.json", "worker.log.txt", "private-key.md", "settings.json")
        for name in names:
            (self.roots[0] / name).write_bytes(b"PRIVATE_FILE_FIXTURE")
        (self.roots[0] / "large.md").write_bytes(b"x" * (snapshot.MAX_FILE + 1))
        original = custody._read
        def restricted(path, limit):
            self.assertNotIn(path.name, names)
            return original(path, limit)
        with mock.patch.object(custody, "_read", side_effect=restricted):
            result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["content_bytes_read"], 0)
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertNotIn("PRIVATE_FILE_FIXTURE", json.dumps(result))
        self.assertNotIn("credentials.json", json.dumps(result))

    def test_secret_directories_not_enumerated(self):
        secret = self.roots[0] / "sessions"
        secret.mkdir()
        (secret / "nested.md").write_bytes(b"never read")
        original = snapshot.os.scandir
        def restricted(path):
            self.assertNotEqual(path, secret)
            return original(path)
        with mock.patch.object(snapshot.os, "scandir", side_effect=restricted):
            result = self.run_task()
        self.assertNotIn("nested.md", json.dumps(result))
        self.assertIn("SECRET_METADATA_ONLY", self.reasons(result))

    def test_total_content_budget_is_global_and_includes_redacted_reads(self):
        payload = (b"safe original record\n" * snapshot.MAX_FILE)[:snapshot.MAX_FILE]
        for index in range(17):
            (self.roots[index % 2] / f"row-{index}.txt").write_bytes(payload)
        result = self.run_task()
        self.assertEqual(result["coverage"]["content_bytes_read"], snapshot.MAX_CONTENT)
        self.assertEqual(result["coverage"]["originals_returned"], 16)
        self.assertIn("TOTAL_CONTENT_LIMIT", self.reasons(result))
        self.assertFalse(result["coverage"]["scope_complete"])

    def test_opaque_long_run_is_bounded_and_redacted(self):
        raw = b"x" * snapshot.MAX_FILE
        (self.roots[0] / "opaque.md").write_bytes(raw)
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertEqual(result["coverage"]["content_bytes_read"], len(raw))
        self.assertIn("CONTENT_REDACTED", self.reasons(result))
        self.assertEqual(result["discoveries"][0]["sha256"], custody._sha(raw))

    def test_json_array_and_placeholder_original_not_reserialized(self):
        raw = b'[ {"identity":"observed","token":"[REDACTED]"}, "source" ]\r\n'
        (self.roots[0] / "array.json").write_bytes(raw)
        (self.roots[0] / "safe.txt").write_bytes(b"password=[MISSING]\n")
        result = self.run_task()
        self.assertTrue(result["coverage"]["scope_complete"], result)
        originals = {row["path"]: row for row in result["discoveries"]}
        self.assertEqual(originals["array.json"]["original_text"].encode(), raw)
        self.assertEqual(originals["array.json"]["sha256"], custody._sha(raw))

    def test_enumeration_never_consumes_more_than_global_budget(self):
        (self.roots[0] / "safe.md").write_bytes(b"safe")
        observed = []
        class Unlimited:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __next__(self):
                observed.append(True)
                if len(observed) > 256:
                    raise AssertionError("enumeration exceeded global budget")
                return SimpleNamespace(name="safe.md")
        with mock.patch.object(snapshot.os, "scandir", return_value=Unlimited()):
            result = self.run_task()
        self.assertEqual(len(observed), 256)
        self.assertEqual(result["coverage"]["entries_observed"], 256)
        self.assertTrue(all(len(page["record_ids"]) <= 64 for page in result["pages"]))

    def test_metadata_and_original_identity_must_match(self):
        path = self.roots[0] / "record.md"
        path.write_bytes(b"old bytes")
        original = custody._read
        def replaced(target, limit):
            if target == path:
                replacement = self.roots[0] / "replacement.md"
                replacement.write_bytes(b"new bytes")
                replacement.replace(path)
            return original(target, limit)
        with mock.patch.object(custody, "_read", side_effect=replaced):
            result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertIn("file_changed_during_read", self.reasons(result))

    def test_file_access_denied_not_absent_or_complete(self):
        path = self.roots[0] / "denied.md"
        path.write_bytes(b"source")
        original = custody._read
        def denied(target, limit):
            if target == path:
                raise PermissionError("PRIVATE_EXCEPTION")
            return original(target, limit)
        with mock.patch.object(custody, "_read", side_effect=denied):
            result = self.run_task()
        self.assertIn("ACCESS_DENIED", self.reasons(result))
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(result))

    def test_redacted_bytes_do_not_refill_content_budget(self):
        (self.roots[0] / "opaque.md").write_bytes(b"x" * snapshot.MAX_FILE)
        for index in range(16):
            (self.roots[1] / f"row-{index}.md").write_bytes(
                (b"safe original\n" * snapshot.MAX_FILE)[:snapshot.MAX_FILE])
        result = self.run_task()
        self.assertEqual(result["coverage"]["content_bytes_read"], snapshot.MAX_CONTENT)
        self.assertEqual(result["coverage"]["originals_returned"], 15)
        self.assertIn("CONTENT_REDACTED", self.reasons(result))
        self.assertIn("TOTAL_CONTENT_LIMIT", self.reasons(result))

    def test_secret_content_is_held_but_original_sha_retained(self):
        cases = {"one.md": b"password=PRIVATE_CONTENT_FIXTURE",
            "two.json": b'{"nested":{"access_token":"PRIVATE_CONTENT_FIXTURE"}}',
            "three.json": b'{"to\\u006ben":123456789}',
            "four.json": b'{"session_id":"PRIVATE_CONTENT_FIXTURE"}',
            "five.txt": b"Bearer PRIVATE_CONTENT_FIXTURE",
            "six.json": b'{"credentials":{"value":"PRIVATE_CONTENT_FIXTURE"}}',
            "seven.json": b'{"api_key":"","nested":"password=PRIVATE_CONTENT_FIXTURE"}'}
        for name, raw in cases.items():
            (self.roots[0] / name).write_bytes(raw)
        result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertNotIn("PRIVATE_CONTENT_FIXTURE", json.dumps(result))
        for record in result["discoveries"]:
            self.assertEqual(record["sha256"], custody._sha(cases[record["path"]]))
            self.assertNotIn("original_text", record)

    def test_bad_utf8_nul_duplicate_json_and_nested_json_held(self):
        for index, raw in enumerate((b"\xff", b"nul\x00text", b'{"a":1,"a":2}', b"{" * 10000)):
            (self.roots[0] / f"bad-{index}.json").write_bytes(raw)
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertIn("CONTENT_REDACTED", self.reasons(result))

    def test_symlink_directory_symlink_file_hardlink_and_root_rejected(self):
        actual = self.roots[1] / "original.md"
        actual.write_bytes(b"safe")
        (self.roots[0] / "link.md").symlink_to(actual)
        (self.roots[0] / "directory").symlink_to(self.roots[1], target_is_directory=True)
        os.link(actual, self.roots[0] / "hard.md")
        result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertIn("reparse_path_rejected", self.reasons(result))
        self.assertIn("hardlink_rejected", self.reasons(result))
        (self.roots[0] / "link.md").unlink()
        (self.roots[0] / "directory").unlink()
        (self.roots[0] / "hard.md").unlink()
        self.roots[0].rmdir()
        self.roots[0].symlink_to(self.roots[1], target_is_directory=True)
        result = self.run_task()
        self.assertEqual(result["roots"][0]["state"], "UNREADABLE")
        self.assertEqual(result["roots"][0]["reason"], "reparse_path_rejected")

    def test_windows_reparse_attribute_and_directory_hardlink(self):
        directory = self.roots[0]
        info = directory.lstat()
        attributes = {k: getattr(info, k) for k in ("st_mode", "st_nlink", "st_dev", "st_ino", "st_size", "st_mtime_ns")}
        real_lstat = Path.lstat
        def fake_lstat(path):
            return SimpleNamespace(**attributes, st_file_attributes=0x400) if path == directory else real_lstat(path)
        with mock.patch.object(Path, "lstat", fake_lstat):
            result = self.run_task()
        self.assertEqual(result["roots"][0]["reason"], "reparse_path_rejected")
        with mock.patch.object(snapshot, "os", SimpleNamespace(name="nt")):
            with mock.patch.object(custody, "_plain"):
                with mock.patch.object(Path, "lstat", return_value=SimpleNamespace(**{**attributes, "st_nlink": 2})):
                    with self.assertRaisesRegex(custody.CustodyError, "directory_hardlink_rejected"):
                        snapshot._directory(directory)

    def test_source_symlink_or_hardlink_cannot_authenticate(self):
        source = self.package / "qf_factory_maintenance_snapshot.py"
        external = self.base / "source-copy.py"
        external.write_bytes(source.read_bytes())
        source.unlink()
        source.symlink_to(external)
        self.assertEqual(self.run_task()["failure_reason"], "reparse_path_rejected")
        source.unlink()
        os.link(external, source)
        self.assertEqual(self.run_task()["failure_reason"], "hardlink_rejected")

    def test_scandir_permission_and_directory_mutation_explicit_gaps(self):
        original = snapshot.os.scandir
        def denied(path):
            if path == self.roots[0]:
                raise PermissionError("PRIVATE_EXCEPTION")
            return original(path)
        with mock.patch.object(snapshot.os, "scandir", side_effect=denied):
            result = self.run_task()
        self.assertIn("ACCESS_DENIED", self.reasons(result))
        self.assertEqual(result["roots"][0]["state"], "UNREADABLE")
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(result))
        count = 0
        original_directory = snapshot._directory
        def changed(path):
            nonlocal count
            key = original_directory(path)
            if path == self.roots[0]:
                count += 1
                if count >= 2:
                    return (*key[:3], key[3] + 1)
            return key
        with mock.patch.object(snapshot, "_directory", side_effect=changed):
            result = self.run_task()
        self.assertIn("directory_changed", self.reasons(result))

    def test_safe_read_detects_mutation_without_returning_text(self):
        path = self.roots[0] / "changing.md"
        path.write_bytes(b"safe")
        original = Path.open
        def changed(target, *args, **kwargs):
            if target == path and args == ("rb",):
                return io.BytesIO(b"fake")
            return original(target, *args, **kwargs)
        with mock.patch.object(Path, "open", changed):
            result = self.run_task()
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertFalse(result["coverage"]["scope_complete"])

    def test_deadline_held_no_originals(self):
        with mock.patch.object(snapshot.time, "monotonic", side_effect=(0.0, 61.0)):
            result = self.run_task()
        self.assertEqual(result["failure_reason"], "total_deadline_exceeded")
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertEqual(result["discoveries"], [])

    def test_carver_f1_exact_encoded_secret_originals_are_held(self):
        secret = "SYNTHETIC_REVIEW_ONLY_NOT_A_REAL_CREDENTIAL_7"
        specimens = {
            "base64.txt": base64.b64encode(("password=" + secret).encode()),
            "percent.txt": ("password%3D" + secret).encode(),
            "hexescape.txt": ("".join("\\x%02x" % ord(c) for c in "password") + "=" + secret).encode(),
        }
        for name, raw in specimens.items():
            (self.roots[0] / name).write_bytes(raw)
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertFalse(result["coverage"]["scope_complete"])
        self.assertNotIn(secret, json.dumps(result))
        for record in result["discoveries"]:
            self.assertNotIn("original_text", record)
            self.assertEqual(record["sha256"], custody._sha(specimens[record["path"]]))

    def test_carver_f2_nonfinite_json_is_not_an_original(self):
        specimens = {"nan.json": b'{"reading":NaN}', "inf.json": b"[Infinity,-Infinity]",
                     "overflow.json": b'{"reading":1e1000}'}
        for name, raw in specimens.items():
            (self.roots[0] / name).write_bytes(raw)
        result = self.run_task()
        self.assertTrue(result["status_ok"])
        self.assertEqual(result["coverage"]["originals_returned"], 0)
        self.assertFalse(result["coverage"]["scope_complete"])

    def test_carver_f3_late_runtime_identity_drift_withholds_originals(self):
        path = self.roots[0] / "observed.md"
        path.write_bytes(b"original synthetic evidence\n")
        original = custody._read
        for field, value in (("node_id", "local-02"), ("_runtime_source_hash", "b" * 64),
                             ("work_dir", self.base / "other")):
            before = getattr(self.worker, field)
            def drift(target, limit):
                raw = original(target, limit)
                if target == path:
                    setattr(self.worker, field, value)
                return raw
            with mock.patch.object(custody, "_read", side_effect=drift):
                result = self.run_task()
            self.assertFalse(result["status_ok"], field)
            self.assertEqual(result["coverage"]["originals_returned"], 0)
            self.assertEqual(result["discoveries"], [])
            setattr(self.worker, field, before)

    def test_carver_f4_preloaded_fake_system_helper_is_not_token_evidence(self):
        rogue = ModuleType("deepseek_harness_canary")
        rogue.__file__ = str(self.package / "deepseek_harness_canary.py")
        rogue._is_system_process = mock.Mock(return_value=True)
        with mock.patch.dict(sys.modules, {"deepseek_harness_canary": rogue}):
            with mock.patch.object(snapshot, "_native_system_sid", return_value=None, create=True):
                result = self.run_task()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["failure_reason"], "system_token_required")
        self.assertNotIn("process", result)
        rogue._is_system_process.assert_not_called()

    def test_carver_f5_final_source_callback_guard_drift_withholds_originals(self):
        path = self.roots[0] / "original.md"
        path.write_bytes(b"Synthetic original under initially valid claim\n")
        target = self.package / "deepseek_harness_canary.py"
        original = custody._read
        for kind in ("claim", "pointer", "manifest", "node", "runtime_hash", "deadline"):
            self.worker._current_claim_context["lease_token"] = "PRIVATE_CLAIM_FIXTURE"
            self.worker.node_id = "local-01"
            self.worker._runtime_source_hash = self.manifest["source_hash"]
            self.bind()
            count = 0
            clock = [0.0]
            def drift(file, limit):
                nonlocal count
                raw = original(file, limit)
                if file == target:
                    count += 1
                    if count == 2:
                        if kind == "claim":
                            self.worker._current_claim_context["lease_token"] = "SYNTHETIC_LATE_CHANGED_LEASE"
                        elif kind == "pointer":
                            (self.work / "active_worker_release.json").write_bytes(b"{}")
                        elif kind == "manifest":
                            (self.package / "worker_release_manifest.json").write_bytes(b"{}")
                        elif kind == "node":
                            self.worker.node_id = "local-02"
                        elif kind == "runtime_hash":
                            self.worker._runtime_source_hash = "b" * 64
                        else:
                            clock[0] = 61.0
                return raw
            with mock.patch.object(custody, "_read", side_effect=drift):
                with mock.patch.object(snapshot.time, "monotonic", side_effect=lambda: clock[0]):
                    result = self.run_task()
            self.assertEqual(count, 2, kind)
            self.assertFalse(result["status_ok"], kind)
            self.assertEqual(result["coverage"]["originals_returned"], 0)
            self.assertEqual(result["discoveries"], [])

    def test_encoded_variants_and_short_payloads_never_return_originals(self):
        secret = b"pwd=42"
        samples = [base64.b64encode(secret), base64.urlsafe_b64encode(b"token=42"),
                   b"note: " + base64.b64encode(b"password=SYNTHETIC_ONLY"),
                   b"note: " + b"password=SYNTHETIC_ONLY".hex().encode(),
                   b"note: \\x70wd=42", b"pwd%3d42", b"base64: QUJDREVGR0hJSktMTU5PUA==",
                   b"YWJjZGVm"]
        for raw in samples:
            with self.subTest(raw=raw):
                with self.assertRaises(custody.CustodyError):
                    snapshot._safe_text(raw)

    def test_short_plain_text_and_binary_sha_identity_still_return_original_bytes(self):
        raw = b'{"identity":"93e621fad27c8bda942201d839c621f31bb72548acabb5c07561ffbce1965c80", "ok":true}\r\n'
        self.assertEqual(snapshot._safe_json(raw).encode(), raw)
        self.assertEqual(snapshot._safe_text(b"safe original record\n"), "safe original record\n")

    def test_nonfinite_activation_metadata_fail_closed_before_root_reads(self):
        pointer = self.work / "active_worker_release.json"
        pointer.write_bytes(b'{"value":NaN}')
        with mock.patch.object(snapshot.os, "scandir", side_effect=AssertionError("scan forbidden")):
            result = self.run_task()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["failure_reason"], "nonfinite_json_rejected")
        self.assertEqual(result["discoveries"], [])

    def test_terminal_manifest_read_callbacks_cannot_invalidate_root_guards(self):
        (self.roots[0] / "original.md").write_bytes(b"safe original\n")
        source = self.package / "deepseek_harness_canary.py"
        manifest = self.package / "worker_release_manifest.json"
        original = custody._read
        for kind in ("claim", "pointer", "node", "deadline"):
            self.worker._current_claim_context["claim_id"] = "claim-fixture"
            self.worker.node_id = "local-01"
            self.bind()
            source_reads = 0
            clock = [0.0]
            def changed(target, limit):
                nonlocal source_reads
                raw = original(target, limit)
                if target == source:
                    source_reads += 1
                if target == manifest and source_reads == 2:
                    if kind == "claim":
                        self.worker._current_claim_context["claim_id"] = "other"
                    elif kind == "pointer":
                        (self.work / "active_worker_release.json").write_bytes(b"{}")
                    elif kind == "node":
                        self.worker.node_id = "local-02"
                    else:
                        clock[0] = 61.0
                return raw
            with mock.patch.object(custody, "_read", side_effect=changed):
                with mock.patch.object(snapshot.time, "monotonic", side_effect=lambda: clock[0]):
                    result = self.run_task()
            self.assertFalse(result["status_ok"], kind)
            self.assertEqual(result["discoveries"], [])
            self.assertEqual(result["coverage"]["originals_returned"], 0)

    def test_transient_package_guard_failure_revokes_all_originals_and_keeps_gaps(self):
        (self.roots[0] / "original.md").write_bytes(b"safe original\n")
        (self.roots[0] / "session.json").write_bytes(b"never opened")
        original = custody._read
        content_read = False
        denied = False
        def transient(target, limit):
            nonlocal content_read, denied
            if target.name == "active_worker_release.json" and content_read and not denied:
                denied = True
                raise PermissionError("PRIVATE_EXCEPTION")
            raw = original(target, limit)
            if target.name == "original.md":
                content_read = True
            return raw
        with mock.patch.object(custody, "_read", side_effect=transient):
            result = self.run_task()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["discoveries"], [])
        self.assertIn("package_changed", self.reasons(result))
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(result))

    def test_terminal_native_token_loss_withholds_originals(self):
        (self.roots[0] / "original.md").write_bytes(b"safe original\n")
        with mock.patch.object(snapshot, "_native_system_sid", side_effect=("S-1-5-18", None)):
            result = self.run_task()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["failure_reason"], "system_token_required")
        self.assertEqual(result["discoveries"], [])

    def test_short_padded_base64_credentials_are_held(self):
        for text in (b"cHdkPTc=", b'{"note":"cHdkPTc="}', b"cHdkPQ=="):
            with self.subTest(text=text):
                with self.assertRaises(custody.CustodyError):
                    snapshot._safe_text(text)

    def test_native_token_api_reads_current_process_and_releases_handles(self):
        import ctypes
        from ctypes import wintypes
        advapi, kernel = mock.Mock(), mock.Mock()
        kernel.GetCurrentProcess.return_value = 123
        sid_buffer = ctypes.create_unicode_buffer("S-1-5-18")
        def opened(process, access, pointer):
            self.assertEqual((process, access), (123, 8))
            ctypes.cast(pointer, ctypes.POINTER(wintypes.HANDLE))[0] = wintypes.HANDLE(456)
            return True
        def information(handle, kind, buffer, size, length):
            self.assertEqual(kind, 1)
            ctypes.cast(length, ctypes.POINTER(wintypes.DWORD))[0] = ctypes.sizeof(ctypes.c_void_p)
            if buffer is None:
                return False
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.c_void_p(789)
            return True
        def converted(sid, pointer):
            self.assertEqual(sid, 789)
            ctypes.cast(pointer, ctypes.POINTER(wintypes.LPWSTR))[0] = ctypes.cast(sid_buffer, wintypes.LPWSTR)
            return True
        advapi.OpenProcessToken.side_effect = opened
        advapi.GetTokenInformation.side_effect = information
        advapi.ConvertSidToStringSidW.side_effect = converted
        with mock.patch.object(snapshot, "os", SimpleNamespace(name="nt")):
            with mock.patch.object(ctypes, "WinDLL", side_effect=(advapi, kernel), create=True):
                self.assertEqual(NATIVE_TOKEN_READER(), "S-1-5-18")
        self.assertEqual(advapi.GetTokenInformation.call_count, 2)
        kernel.LocalFree.assert_called_once()
        kernel.CloseHandle.assert_called_once()

    def test_native_token_api_unknown_and_oversized_reads_do_not_confirm_system(self):
        import ctypes
        from ctypes import wintypes
        for invalid_length in (0, 1, 4097):
            advapi, kernel = mock.Mock(), mock.Mock()
            advapi.OpenProcessToken.return_value = True
            def length_only(handle, kind, buffer, size, length):
                ctypes.cast(length, ctypes.POINTER(wintypes.DWORD))[0] = invalid_length
                return False
            advapi.GetTokenInformation.side_effect = length_only
            with mock.patch.object(snapshot, "os", SimpleNamespace(name="nt")):
                with mock.patch.object(ctypes, "WinDLL", side_effect=(advapi, kernel), create=True):
                    self.assertIsNone(NATIVE_TOKEN_READER())
            advapi.ConvertSidToStringSidW.assert_not_called()
            kernel.CloseHandle.assert_called_once()

    def test_root_reparse_failure_preserves_rejection_not_missing_and_clears_other_originals(self):
        (self.roots[0] / "original.md").write_bytes(b"safe original\n")
        self.roots[1].rmdir()
        self.roots[1].symlink_to(self.roots[0], target_is_directory=True)
        result = self.run_task()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["roots"][1]["state"], "UNREADABLE")
        self.assertIn("reparse_path_rejected", self.reasons(result))
        self.assertEqual(result["discoveries"], [])


if __name__ == "__main__":
    unittest.main()
