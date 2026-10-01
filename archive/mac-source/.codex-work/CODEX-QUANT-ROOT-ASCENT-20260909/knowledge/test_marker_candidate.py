import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import marker_candidate as m


class FakeDrive:
    def __init__(self, revision=1):
        self.content = m.marker(revision)
        self.writes = 0
        self.account_value = m.ACCOUNT
        self.failures = []
        self.read_failures = []
        self.permissions = [{"type": "user", "role": "owner"}]
        self.shared = False
        self.next_page = None
        self.ids = [m.FILE]
        self.commit_timeout = False
        self.ignore_writes = False
        self.metadata_reads = 0

    def account(self):
        return self.account_value

    def metadata(self, file_id):
        self.metadata_reads += 1
        row = {"id": file_id, "shared": self.shared, "trashed": False,
               "permissions": copy.deepcopy(self.permissions), "capabilities": {"canShare": True}}
        if file_id == m.FOLDER:
            row.update(name=m.MISSION, mimeType="application/vnd.google-apps.folder")
        else:
            row.update(name=m.NAME, mimeType="text/plain", size=str(len(self.content)), parents=[m.FOLDER])
        return row

    def siblings(self):
        return {"files": [{"id": x} for x in self.ids], "nextPageToken": self.next_page}

    def read(self):
        if self.read_failures:
            raise self.read_failures.pop(0)
        return self.content

    def update(self, content):
        self.writes += 1
        if self.failures:
            raise self.failures.pop(0)
        if not self.ignore_writes:
            self.content = content
        if self.commit_timeout:
            self.commit_timeout = False
            raise m.ApiFailure(0, True)


class PublicationTests(unittest.TestCase):
    def publish(self, api, revision=2):
        return m.publish(api, revision, sleep=lambda _: None)

    def test_increment_and_exact_readback(self):
        api = FakeDrive()
        result = self.publish(api)
        self.assertEqual(api.content, m.marker(2))
        self.assertEqual(result["sha256"], hashlib.sha256(api.content).hexdigest())
        self.assertTrue(result["readback_verified"])
        self.assertEqual(api.writes, 1)

    def test_dedup_after_restart_does_not_need_local_receipt(self):
        api = FakeDrive()
        self.publish(api)
        result = self.publish(api)
        self.assertEqual(result["outcome"], "DEDUP_NOOP")
        self.assertEqual(api.writes, 1)

    def test_commit_response_lost_reconciles_without_second_write(self):
        api = FakeDrive()
        api.commit_timeout = True
        self.assertTrue(self.publish(api)["readback_verified"])
        self.assertEqual(api.writes, 1)

    def test_transient_retries_are_bounded(self):
        api = FakeDrive()
        api.failures = [m.ApiFailure(503, True)] * 3
        with self.assertRaisesRegex(m.Gap, "READBACK_MISMATCH"):
            self.publish(api)
        self.assertEqual(api.writes, 3)

    def test_recovery_on_later_scheduler_run(self):
        api = FakeDrive()
        api.failures = [m.ApiFailure(429, True)] * 3
        with self.assertRaises(m.Gap):
            self.publish(api)
        self.assertEqual(api.content, m.marker(1))
        self.assertTrue(self.publish(api)["readback_verified"])

    def test_auth_failure_is_not_retried(self):
        api = FakeDrive()
        api.failures = [m.ApiFailure(401)]
        with self.assertRaisesRegex(m.ApiFailure, "DRIVE_HTTP_401"):
            self.publish(api)
        self.assertEqual(api.writes, 1)

    def test_read_failure_has_no_write(self):
        api = FakeDrive()
        api.read_failures = [m.ApiFailure(503, True)] * 3
        with self.assertRaises(m.ApiFailure):
            self.publish(api)
        self.assertEqual(api.writes, 0)

    def test_readback_failure_is_not_success(self):
        api = FakeDrive()
        api.ignore_writes = True
        with self.assertRaisesRegex(m.Gap, "READBACK_MISMATCH"):
            self.publish(api)
        self.assertEqual(api.writes, 3)

    def test_private_and_unknown_permissions_fail_closed(self):
        for shared, permissions in [(True, [{"type": "anyone", "role": "reader"}]),
                                    (False, []), (False, [{"type": "user", "role": "writer"}])]:
            with self.subTest(shared=shared, permissions=permissions):
                api = FakeDrive()
                api.shared, api.permissions = shared, permissions
                with self.assertRaisesRegex(m.Gap, "PRIVATE_ACCESS_NOT_VERIFIED"):
                    self.publish(api)
                self.assertEqual(api.writes, 0)

    def test_duplicates_and_pagination_fail_closed(self):
        for ids, page in [([m.FILE, "another-id"], None), ([m.FILE], "opaque"), ([], None)]:
            api = FakeDrive()
            api.ids, api.next_page = ids, page
            with self.assertRaisesRegex(m.Gap, "DUPLICATE_OR_INCOMPLETE_LIST"):
                self.publish(api)
            self.assertEqual(api.writes, 0)

    def test_wrong_account_no_write(self):
        api = FakeDrive()
        api.account_value = "different@example.invalid"
        with self.assertRaisesRegex(m.Gap, "ACCOUNT_IDENTITY_MISMATCH"):
            self.publish(api)
        self.assertEqual(api.writes, 0)

    def test_stale_source_cannot_rollback(self):
        api = FakeDrive(3)
        with self.assertRaisesRegex(m.Gap, "STALE_SOURCE"):
            self.publish(api)
        self.assertEqual(api.writes, 0)

    def test_no_skipped_increments(self):
        api = FakeDrive()
        with self.assertRaisesRegex(m.Gap, "NON_INCREMENTAL_REVISION"):
            self.publish(api, 3)
        self.assertEqual(api.writes, 0)

    def test_no_raw_content_promotion(self):
        api = FakeDrive()
        api.content = b"An unrelated project record.\n"
        with self.assertRaisesRegex(m.Gap, "REMOTE_CONTENT_OUT_OF_SCOPE"):
            self.publish(api)
        self.assertEqual(api.writes, 0)

    def test_mac_offline_has_no_dependency(self):
        api = FakeDrive()
        with patch("pathlib.Path.read_text", side_effect=OSError("Mac unavailable")):
            self.assertTrue(self.publish(api)["readback_verified"])

    def test_revision_validation(self):
        for value in (None, 0, -1, 1001, True, "2"):
            with self.assertRaises(m.Gap):
                m.marker(value)

    def test_lock_and_atomic_receipt_are_local_projection_only(self):
        with tempfile.TemporaryDirectory(dir=str(Path(__file__).parent)) as tmp:
            directory = Path(tmp)
            with m.single_writer(directory):
                with self.assertRaisesRegex(m.Gap, "WRITER_BUSY"):
                    with m.single_writer(directory):
                        self.fail("second writer entered")
                result = self.publish(FakeDrive())
                m.receipt(directory, result)
            self.assertEqual(json.loads((directory / "marker-last-verified.json").read_text()), result)
            self.assertEqual((directory / "marker-last-verified.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual(sorted(p.name for p in directory.iterdir()),
                             ["marker-last-verified.json", "marker-writer.lock"])
            with m.single_writer(directory):
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
