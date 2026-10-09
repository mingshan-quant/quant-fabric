"""Temp-only metadata fixtures. No Worker, shell, credentials, or body bypass."""
from collections import deque
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'tests/support'))
sys.path.insert(0, str(BASE / 'runtime/worker'))
import qf_factory_maintenance_snapshot as snapshot
import qf_worker_lifecycle as custody


def evidence():
    return {'roots': [], 'pages': [], 'discoveries': [], 'coverage': {
        'entries_observed': 0, 'content_bytes_read': 0, 'originals_returned': 0,
        'gaps': [], 'scope_complete': False, 'enumeration_complete': False}}


class MetadataTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root0 = self.base / 'maintenance'; self.root0.mkdir()
        self.root1 = self.base / 'onboarding'; self.root1.mkdir()
        # Only Windows syntax is substituted for temp fixtures. Custody stays real.
        self.syntax = patch.object(snapshot.guarded, '_windows_path')
        self.syntax.start(); self.addCleanup(self.syntax.stop)

    def collect(self):
        result = evidence()
        with patch.object(snapshot, 'ROOTS', (self.root0, self.root1)):
            snapshot._collect(result, lambda: None)
        return result

    def test_two_real_hardlinks_have_metadata_without_body_and_preserve_refusal(self):
        source = self.base / 'synthetic-outside-alias'; source.write_bytes(b'NO_BODY_READ')
        for name in ('a.txt', 'b.txt'):
            os.link(source, self.root1 / name)
        with patch.object(custody, '_read', side_effect=AssertionError('hardlink body forbidden')):
            result = self.collect()
        self.assertEqual(result['roots'][1]['state'], 'PRESENT')
        self.assertEqual(result['roots'][1]['enumeration_state'], 'EXHAUSTED')
        rows = [r for r in result['discoveries'] if r['root_id'] == 1]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row['depth'], 0)
            self.assertEqual(row['kind'], 'FILE')
            self.assertEqual(row['links'], 3)
            self.assertEqual(row['bytes'], 12)
            self.assertEqual(row['device'], source.lstat().st_dev)
            self.assertEqual(row['file_id'], source.lstat().st_ino)
            self.assertFalse(row['symbolic_link']); self.assertFalse(row['reparse_point'])
            self.assertEqual(row['reason'], 'hardlink_rejected')
            self.assertIn(row['path'], ('a.txt', 'b.txt'))
            self.assertFalse(row['content_opened']); self.assertNotIn('sha256', row)
        self.assertFalse(result['coverage']['scope_complete'])
        self.assertEqual(result['coverage']['originals_returned'], 0)
        self.assertEqual(result['coverage']['content_bytes_read'], 0)

    def test_secret_hardlink_name_redacted_but_custody_cause_not_replaced(self):
        path = self.root1 / 'token.txt'; path.write_bytes(b'SYNTHETIC_ONLY')
        os.link(path, self.base / 'alias')
        with patch.object(custody, '_read', side_effect=AssertionError('no body')):
            row = self.collect()['discoveries'][0]
        self.assertEqual(row['path'], '[REDACTED]')
        self.assertEqual(row['name_validation'], 'REDACTED')
        self.assertEqual(row['reason'], 'hardlink_rejected')
        self.assertEqual(row['links'], 2)
        self.assertEqual(row['kind'], 'FILE')

    def test_opaque_name_remains_redacted_even_with_metadata(self):
        path = self.root1 / 'abc.txt'; path.write_bytes(b'OK\n')
        os.link(path, self.base / 'alias')
        with patch.object(snapshot, '_scan_encoded', side_effect=custody.CustodyError('opaque_encoded_content_redacted')):
            row = self.collect()['discoveries'][0]
        self.assertEqual(row['path'], '[REDACTED]')
        self.assertEqual(row['name_hold_reason'], 'opaque_encoded_content_redacted')
        self.assertEqual(row['reason'], 'hardlink_rejected')

    def test_final_symlink_metadata_does_not_follow_or_open_external_body(self):
        external = self.base / 'external'; external.write_bytes(b'NEVER_READ')
        (self.root1 / 'a.txt').symlink_to(external)
        with patch.object(custody, '_read', side_effect=AssertionError('no symlink body')):
            row = self.collect()['discoveries'][0]
        self.assertEqual(row['kind'], 'SYMLINK')
        self.assertTrue(row['symbolic_link'])
        self.assertEqual(row['reason'], 'reparse_path_rejected')
        self.assertFalse(row['content_opened'])

    def test_unsafe_parent_stops_before_final_lstat(self):
        outside = self.base / 'outside'; outside.mkdir()
        alias = self.root1 / 'dir'; alias.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(custody.CustodyError, 'reparse_path_rejected'):
            snapshot._metadata(alias / 'not-opened.txt')

    def test_metadata_failure_has_no_invented_identity_or_body(self):
        (self.root1 / 'a.txt').write_bytes(b'OK\n')
        original = snapshot._metadata
        def observe(path):
            if path.name == 'a.txt':
                raise PermissionError('synthetic-detail-must-not-be-serialized')
            return original(path)
        with patch.object(snapshot, '_metadata', side_effect=observe), patch.object(custody, '_read', side_effect=AssertionError('no body')):
            row = self.collect()['discoveries'][0]
        self.assertFalse(row['content_opened']); self.assertNotIn('links', row)
        self.assertEqual(row['path'], '[REDACTED]')
        self.assertNotIn('synthetic-detail', str(row))

    def test_posix_directory_links_are_typed_and_not_file_hardlinks(self):
        if os.name == 'nt':
            self.skipTest('POSIX directory child-link semantics only; Windows branch tested separately')
        directory = self.root1 / 'a'; directory.mkdir()
        (directory / 'b').mkdir()
        result = self.collect()
        row = next(r for r in result['discoveries'] if r['path'] == 'a')
        self.assertEqual(row['kind'], 'DIRECTORY')
        self.assertGreaterEqual(row['links'], 2)
        self.assertEqual(row['state'], 'DIRECTORY_QUEUED')
        self.assertFalse(row['content_opened'])

    def test_windows_directory_multilink_rejection_still_has_type_diagnosis(self):
        directory = self.root1 / 'a'; directory.mkdir()
        result = evidence()
        original = Path.lstat
        info = directory.lstat()
        values = {name: getattr(info, name) for name in ('st_mode', 'st_size', 'st_mtime_ns', 'st_dev', 'st_ino')}
        forced = SimpleNamespace(**values, st_nlink=2, st_file_attributes=0)
        def metadata(path, *args, **kwargs):
            return forced if path == directory else original(path, *args, **kwargs)
        with patch.object(snapshot, 'os', SimpleNamespace(name='nt')), patch.object(Path, 'lstat', metadata):
            snapshot._entry(result, 1, self.root1, self.root1, 'a', 0, 11, deque(), lambda: None)
        row = result['discoveries'][0]
        self.assertEqual(row['kind'], 'DIRECTORY')
        self.assertEqual(row['reason'], 'directory_hardlink_rejected')
        self.assertGreaterEqual(row['links'], 2)
        self.assertFalse(row['content_opened'])

    def test_new_scope_keeps_roots_limits_and_private_hardlink_policy(self):
        self.assertEqual(snapshot.SCOPE['hardlink_policy'], 'REJECT_NO_EXCEPTIONS')
        self.assertEqual(snapshot.MAX_FILE, 128 * 1024)
        self.assertEqual(snapshot.MAX_CONTENT, 2 * 1024 * 1024)
        self.assertEqual(snapshot.MAX_ENTRIES, 256)
        self.assertEqual(snapshot.MAX_DEPTH, 2)
        self.assertTrue(snapshot.TASK_ID.endswith('-003'))
        self.assertEqual(snapshot.SCOPE['write_scope'], 'NONE')


if __name__ == '__main__':
    unittest.main(verbosity=2)
