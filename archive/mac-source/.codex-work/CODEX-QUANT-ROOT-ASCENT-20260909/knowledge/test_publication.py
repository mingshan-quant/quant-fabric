import copy
import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import marker_candidate as native
import publication_contract as c
import projection_publisher as publisher
import remote_handoff_reader as remote
import mac_handoff_pull as pull
import install_mac_agent as install
import verify_mac_after_deploy as live_verify

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / "latest_handoff.md").read_bytes()


def content_for(revision):
    header, body = SOURCE.decode().split("\n", 1)
    meta = json.loads(header[len(c.HEADER):-4])
    meta["revision"] = revision
    return (c.HEADER + json.dumps(meta, separators=(",", ":")) + " -->\n" + body).encode()


def response(revision=1, last_sha=None):
    content = content_for(revision)
    sha = c.digest(content)
    result = {"status": "UNCHANGED" if last_sha == sha else "CONTENT", "sha256": sha,
              "revision": revision, "host_identity_verified": True, "size": len(content),
              "content_transferred": last_sha != sha}
    if last_sha != sha:
        result["content"] = content.decode()
    return result


class Temporary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=str(HERE))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.content = content_for(1)
        (self.root / "latest_handoff.md").write_bytes(self.content)
        self.manifest = c.validate_document(self.content).copy()
        self.manifest.update(drive_folder_id=c.FOLDER, documents=[{
            "key": "latest_handoff", "path": "latest_handoff.md", "sha256": c.digest(self.content)}])
        self.save_manifest()

    def save_manifest(self):
        c.write_json(self.root / "publication.json", self.manifest)

    def projection(self):
        return c.load_projection(self.root / "publication.json")


class ContractTests(Temporary):
    def test_explicit_hash_bound_document_only(self):
        (self.root / "unlisted.md").write_text("Unlisted raw content")
        manifest, docs = self.projection()
        self.assertEqual([d["name"] for d in docs], ["latest_handoff.md"])

    def test_no_recursive_traversal_absolute_or_private_paths(self):
        for name in ("../latest_handoff.md", "/tmp/raw.md", "a/latest_handoff.md", "google_token.json"):
            self.manifest["documents"][0]["path"] = name
            self.save_manifest()
            with self.assertRaises(c.ContractError):
                self.projection()

    def test_hash_revision_and_designation_required(self):
        for key, value in (("revision", 2), ("canonical", True), ("designated_by", "untrusted"),
                           ("classification", "raw"), ("drive_folder_id", "elsewhere")):
            original = self.manifest[key]
            self.manifest[key] = value
            self.save_manifest()
            with self.assertRaises(c.ContractError):
                self.projection()
            self.manifest[key] = original

    def test_duplicate_refs_and_content_hash_rejected(self):
        self.manifest["documents"].append(self.manifest["documents"][0].copy())
        self.save_manifest()
        with self.assertRaises(c.ContractError):
            self.projection()
        self.manifest["documents"].pop()
        self.manifest["documents"][0]["sha256"] = "0" * 64
        self.save_manifest()
        with self.assertRaises(c.ContractError):
            self.projection()

    def test_symlink_and_oversized_content_rejected(self):
        path = self.root / "latest_handoff.md"
        path.unlink()
        path.symlink_to(HERE / "latest_handoff.md")
        with self.assertRaises(c.ContractError):
            self.projection()
        path.unlink()
        path.write_bytes(b"x" * (c.MAX_BYTES + 1))
        with self.assertRaises(c.ContractError):
            self.projection()

    def test_secret_forms_rejected_without_echo(self):
        for value in (b'"refresh_token":"fixture-value"', b'password = fixture-value',
                      b'-----BEGIN PRIVATE KEY-----', b'Bearer fixture-value'):
            with self.assertRaisesRegex(c.ContractError, "SENSITIVE_CONTENT_REJECTED"):
                c.validate_document(self.content + value)

    def test_non_sensitive_json_supported(self):
        payload = c.validate_document(self.content)
        payload["summary"] = "Reviewed WIP only"
        value = json.dumps(payload).encode()
        self.assertEqual(c.validate_document(value, ".json")["revision"], 1)


class FakePublicationDrive:
    def __init__(self):
        self.objects = {}
        self.writes = 0
        self.reservations = 0
        self.fail = None
        self.commit_timeout = False
        self.shared = False
        self.pages = None
        self.persisted = {}

    def account(self):
        return native.ACCOUNT

    def metadata(self, file_id):
        meta = {"id": file_id, "shared": self.shared, "trashed": False,
                "permissions": [{"type": "user", "role": "owner"}], "capabilities": {"canShare": True}}
        if file_id == c.FOLDER:
            meta.update(name=c.MISSION, mimeType="application/vnd.google-apps.folder")
            return meta
        if file_id not in self.objects:
            raise native.ApiFailure(404)
        doc = self.objects[file_id]
        meta.update(name=doc["name"], mimeType="text/markdown", size=str(len(doc["content"])),
                    parents=[c.FOLDER], appProperties=doc.get("props", publisher.properties(doc)))
        return meta

    def siblings(self, name):
        return {"files": [{"id": k} for k, v in self.objects.items() if v["name"] == name],
                "nextPageToken": self.pages}

    def reserve_id(self):
        self.reservations += 1
        return "reserved-file-id-0001"

    def read(self, file_id):
        return self.objects[file_id]["content"]

    def write(self, file_id, doc, create):
        assert self.persisted["bindings"][doc["key"]]["file_id"] == file_id
        self.writes += 1
        if self.fail:
            raise self.fail
        self.objects[file_id] = copy.deepcopy(doc)
        if self.commit_timeout:
            self.commit_timeout = False
            raise native.ApiFailure(0, True)


class PublisherTests(Temporary):
    def execute(self, api, state=None):
        manifest, docs = self.projection()
        state = {} if state is None else state
        def save(value):
            api.persisted = copy.deepcopy(value)
        return publisher.publish_projection(api, manifest, docs, state, save, sleep=lambda _: None), state

    def test_generated_id_persisted_before_create_then_dedup(self):
        api = FakePublicationDrive()
        result, state = self.execute(api)
        self.assertTrue(result["readback_verified"])
        self.assertEqual(api.writes, 1)
        self.assertEqual(self.execute(api, state)[0]["documents"][0]["outcome"], "DEDUP_NOOP")
        self.assertEqual(api.writes, 1)

    def test_lost_create_response_never_creates_duplicate(self):
        api = FakePublicationDrive()
        api.commit_timeout = True
        self.execute(api)
        self.assertEqual((api.writes, api.reservations, len(api.objects)), (1, 1, 1))

    def test_recovery_after_failed_run_reuses_reserved_id(self):
        api = FakePublicationDrive()
        api.fail = native.ApiFailure(503, True)
        with self.assertRaises(c.ContractError):
            self.execute(api)
        self.assertEqual(api.writes, 3)
        state = copy.deepcopy(api.persisted)
        api.fail = None
        self.execute(api, state)
        self.assertEqual(api.reservations, 1)

    def test_auth_failure_stops_without_retry(self):
        api = FakePublicationDrive()
        api.fail = native.ApiFailure(401)
        with self.assertRaises(native.ApiFailure):
            self.execute(api)
        self.assertEqual(api.writes, 1)

    def test_unknown_same_name_file_is_not_overwritten(self):
        api = FakePublicationDrive()
        doc = self.projection()[1][0]
        doc["props"] = {}
        api.objects["unbound-file-id"] = doc
        with self.assertRaisesRegex(c.ContractError, "FILE_NOT_BOUND"):
            self.execute(api)
        self.assertEqual(api.writes, 0)

    def test_explicit_session_file_binding_can_readback_without_tags(self):
        file_id = "explicit-session-file-id"
        self.manifest["documents"][0]["drive_file_id"] = file_id
        self.save_manifest()
        api = FakePublicationDrive()
        doc = self.projection()[1][0]
        doc["props"] = {}
        api.objects[file_id] = doc
        result, _ = self.execute(api)
        self.assertEqual(result["documents"][0]["outcome"], "DEDUP_NOOP")

    def test_actual_revision_update_keeps_id(self):
        api = FakePublicationDrive()
        _, state = self.execute(api)
        updated = content_for(2)
        (self.root / "latest_handoff.md").write_bytes(updated)
        self.manifest["revision"] = 2
        self.manifest["documents"][0]["sha256"] = c.digest(updated)
        self.save_manifest()
        result, _ = self.execute(api, state)
        self.assertEqual(len(api.objects), 1)
        self.assertEqual(result["documents"][0]["revision"], 2)

    def test_duplicate_pagination_and_sharing_rejected(self):
        for kind in ("duplicate", "page", "shared"):
            api = FakePublicationDrive()
            doc = self.projection()[1][0]
            if kind == "duplicate":
                api.objects = {"first": doc, "second": doc}
            elif kind == "page":
                api.pages = "opaque"
            else:
                api.shared = True
            with self.assertRaises((c.ContractError, native.Gap)):
                self.execute(api)
            self.assertEqual(api.writes, 0)


class PullTests(Temporary):
    def setUp(self):
        super().setUp()
        self.entry = self.root / "Mission.md"
        self.state = self.root / "state"
        pull.initialize(self.entry, self.state, self.root / "publication.json")

    def execute(self, transport):
        return pull.pull_once(self.entry, self.state, transport, sleep=lambda _: None)

    def test_missing_then_actual_content_then_zero_byte_incremental_noop(self):
        before = self.entry.read_bytes()
        result = self.execute(lambda _: {"status": "MISSING", "host_identity_verified": True})
        self.assertEqual(result["status"], "WAITING_FOR_MAIN_HANDOFF")
        self.assertEqual(self.entry.read_bytes(), before)
        self.assertEqual(self.execute(lambda sha: response(1, sha))["status"], "UPDATED")
        stamp = self.entry.stat().st_mtime_ns
        result = self.execute(lambda sha: response(1, sha))
        self.assertEqual((result["status"], result["transferred_bytes"]), ("UNCHANGED", 0))
        self.assertEqual(self.entry.stat().st_mtime_ns, stamp)

    def test_unavailable_retains_last_good_then_recovers(self):
        self.execute(lambda sha: response(1, sha))
        before = self.entry.read_bytes()
        def offline(_):
            raise c.ContractError("SSH_UNAVAILABLE")
        result = self.execute(offline)
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(self.entry.read_bytes(), before)
        self.assertEqual(self.execute(lambda sha: response(2, sha))["status"], "UPDATED")

    def test_local_user_edits_preserved(self):
        self.entry.write_bytes(self.entry.read_bytes() + b"Owner note\n")
        result = self.execute(lambda sha: self.fail("must not call SSH"))
        self.assertEqual(result["status"], "LOCAL_EDIT_CONFLICT")
        self.assertTrue(self.entry.read_bytes().endswith(b"Owner note\n"))

    def test_hash_and_identity_mismatch_rejected(self):
        for key, value in (("sha256", "0" * 64), ("host_identity_verified", False)):
            result = response()
            result[key] = value
            self.assertFalse(self.execute(lambda _: result)["hub_sync_verified"])

    def test_stale_and_same_revision_changed_content_rejected(self):
        self.execute(lambda sha: response(2, sha))
        self.assertEqual(self.execute(lambda sha: response(1, sha))["status"], "STALE_REMOTE_REVISION")
        result = response(2)
        result["content"] += "Unversioned change\n"
        result["sha256"] = c.digest(result["content"].encode())
        self.assertEqual(self.execute(lambda _: result)["status"], "SAME_REVISION_CONTENT_CONFLICT")

    def test_interrupted_local_commit_recovers_from_digest_checkpoint(self):
        original = pull.atomic_write
        def crash_after_write(path, content):
            original(path, content)
            raise OSError("simulated interruption")
        with patch.object(pull, "atomic_write", crash_after_write):
            self.assertEqual(self.execute(lambda sha: response(1, sha))["status"], "PULL_FAILURE_REDACTED")
        result = self.execute(lambda sha: response(1, sha))
        self.assertTrue(result["recovered_interrupted_commit"])
        self.assertEqual(result["status"], "UNCHANGED")

    def test_real_file_reader_only_returns_changed_sanitized_content(self):
        path = self.root / "latest_handoff.md"
        first = remote.read_surface(path, None)
        self.assertEqual(first["status"], "CONTENT")
        second = remote.read_surface(path, first["sha256"])
        self.assertEqual(second["status"], "UNCHANGED")
        self.assertNotIn("content", second)
        path.write_bytes(b"raw unapproved file")
        with self.assertRaises(c.ContractError):
            remote.read_surface(path, None)

    def test_pull_lock_excludes_second_writer(self):
        with pull.lock(self.state):
            with self.assertRaisesRegex(c.ContractError, "WRITER_BUSY"):
                with pull.lock(self.state):
                    self.fail("lock failed")


class LaunchAgentTests(unittest.TestCase):
    def test_controlled_fault_is_an_actual_ssh_failure(self):
        with self.assertRaisesRegex(c.ContractError, "SSH_UNAVAILABLE"):
            live_verify.local_ssh_fault(None)

    def test_process_watchdog_bounds_a_blocked_child(self):
        args = install.configuration()["ProgramArguments"]
        command = [args[0], args[1], args[2].replace("alarm 80", "alarm 1"), "--", "/bin/sleep", "5"]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4)
        self.assertEqual(result.returncode, 124)

    def test_agent_schedule_and_normal_child_exit(self):
        config = install.configuration()
        self.assertEqual(config["StartInterval"], 900)
        self.assertNotIn("KeepAlive", config)
        args = config["ProgramArguments"]
        command = args[:4] + ["/usr/bin/true"]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4)
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
