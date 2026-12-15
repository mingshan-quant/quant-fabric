"""Binding tests for live_account_v1.retain_entry_observation's capture window.

The window is a private directory owned by this process; only regular files
it owns with a hash name count toward the byte budget; expiry and budget are
inclusive at their edges; and a committed request's original is restored
only from a fresh, non-empty, bounded, byte-exact capture.
"""
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

LIMIT = 200


def capture(observed='2026-12-15T00:00:00Z', pad=0):
    raw = json.dumps({'venue': {'observed_at': observed}, 'pad': 'x' * pad}, sort_keys=True).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class EntrySourceWindow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve() / 'live_sources'
        self.directory.mkdir(mode=0o700)
        self.window = self.directory / '.entry-source-window'
        self.cutoff = int(time.time()) - 1000
        limit = patch.object(L, 'LIVE_SOURCE_BYTES', LIMIT)
        limit.start()
        self.addCleanup(limit.stop)

    def retain(self, plan=None, *, eligible=False, latest='a' * 64):
        L.retain_entry_observation(self.directory, latest, plan, eligible=eligible, cutoff=self.cutoff)

    def alias(self, raw, name=None, *, mtime=None):
        self.window.mkdir(mode=0o700, exist_ok=True)
        path = self.window / ((name or hashlib.sha256(raw).hexdigest()) + '.json')
        path.write_bytes(raw)
        if mtime is not None:
            os.utime(path, ns=(mtime, mtime))
        return path

    def test_no_window_is_made_when_nothing_is_eligible(self):
        self.retain()
        self.assertFalse(os.path.lexists(self.window))

    def test_eligible_publication_is_linked_into_a_private_window(self):
        (self.directory / 'LATEST.json').write_bytes(b'{}')
        self.retain(eligible=True)
        self.assertEqual(self.window.stat().st_mode & 0o777, 0o700)
        alias = self.window / ('a' * 64 + '.json')
        self.assertEqual(alias.stat().st_ino, (self.directory / 'LATEST.json').stat().st_ino)
        self.retain(eligible=True)
        self.assertTrue(alias.exists())

    def test_existing_window_is_trimmed_even_when_not_eligible(self):
        expired = self.alias(b'x', mtime=(self.cutoff - 1) * 1_000_000_000)
        self.retain()
        self.assertFalse(expired.exists())

    def test_window_must_be_a_private_directory(self):
        for name in ('group_readable', 'world_readable', 'file', 'symlink'):
            with self.subTest(name=name):
                if name == 'file':
                    self.window.write_bytes(b'')
                    os.chmod(self.window, 0o600)
                elif name == 'symlink':
                    target = self.directory / 'real'
                    target.mkdir(mode=0o700)
                    self.window.symlink_to(target)
                else:
                    self.window.mkdir(mode=0o700)
                    os.chmod(self.window, 0o740 if name == 'group_readable' else 0o704)
                if name == 'file':
                    # A plain file in the window's place is refused before it is used.
                    with self.assertRaises((ReadError, FileExistsError)):
                        self.retain(eligible=True)
                else:
                    with self.assertRaises(ReadError) as caught:
                        self.retain(eligible=True)
                    self.assertEqual(str(caught.exception), 'live_entry_source_window')
                if self.window.is_symlink() or self.window.is_file():
                    self.window.unlink()
                else:
                    os.rmdir(self.window)

    def test_only_owned_regular_hash_named_files_are_managed(self):
        self.window.mkdir(mode=0o700)
        outside = self.directory / 'outside.json'
        outside.write_bytes(b'y' * 10)
        link = self.window / ('b' * 64 + '.json')
        link.symlink_to(outside)
        other = self.window / 'notes.json'
        other.write_bytes(b'z')
        self.cutoff = int(time.time()) + 1000  # everything now counts as expired
        self.retain()
        self.assertTrue(link.is_symlink())
        self.assertTrue(other.exists())
        self.assertTrue(outside.exists())

    def test_expiry_edge_is_kept(self):
        edge = self.alias(b'e', mtime=self.cutoff * 1_000_000_000)
        before = self.alias(b'f', mtime=self.cutoff * 1_000_000_000 - 1)
        self.retain()
        self.assertTrue(edge.exists())
        self.assertFalse(before.exists())

    def test_budget_edge_is_kept_newest_first(self):
        now = self.cutoff * 1_000_000_000 + 10**9
        newest = self.alias(b'n' * 120, mtime=now + 2)
        exact = self.alias(b'o' * (LIMIT - 120), mtime=now + 1)
        self.retain()
        self.assertTrue(newest.exists())
        self.assertTrue(exact.exists())
        over = self.alias(b'p', mtime=now)
        self.retain()
        self.assertFalse(over.exists())
        self.assertTrue(exact.exists())

    def test_original_is_restored_from_fresh_exact_capture(self):
        raw, sha = capture()
        self.alias(raw)
        self.retain({'source_sha256': sha, 'observed_at': '2026-12-15T00:00:00Z'})
        self.assertEqual((self.directory / (sha + '.json')).read_bytes(), raw)

    def test_restore_edges(self):
        raw, sha = capture()
        with self.subTest(name='mtime_equal_cutoff'):
            self.alias(raw, mtime=self.cutoff * 1_000_000_000)
            self.retain({'source_sha256': sha, 'observed_at': '2026-12-15T00:00:00Z'})
            self.assertTrue((self.directory / (sha + '.json')).exists())
        self.setUp()
        with self.subTest(name='size_equal_limit'):
            base = len(capture()[0])
            raw, sha = capture(pad=LIMIT - base)
            self.assertEqual(len(raw), LIMIT)
            self.alias(raw)
            self.retain({'source_sha256': sha, 'observed_at': '2026-12-15T00:00:00Z'})
            self.assertEqual((self.directory / (sha + '.json')).read_bytes(), raw)

    def test_empty_or_mismatched_capture_is_not_restored(self):
        empty = hashlib.sha256(b'').hexdigest()
        self.alias(b'', empty)
        self.retain({'source_sha256': empty, 'observed_at': '2026-12-15T00:00:00Z'})
        self.assertFalse((self.directory / (empty + '.json')).exists())
        raw, sha = capture()
        self.alias(raw)
        for plan in ({'source_sha256': sha, 'observed_at': 'other'},):
            self.retain(plan)
            self.assertFalse((self.directory / (sha + '.json')).exists())
        changed = self.alias(b'{"venue":{"observed_at":"2026-12-15T00:00:00Z"}}', 'c' * 64)
        self.retain({'source_sha256': 'c' * 64, 'observed_at': '2026-12-15T00:00:00Z'})
        self.assertTrue(changed.exists())
        self.assertFalse((self.directory / ('c' * 64 + '.json')).exists())

    def test_existing_original_is_never_overwritten(self):
        raw, sha = capture()
        self.alias(raw)
        original = self.directory / (sha + '.json')
        original.write_bytes(b'kept')
        self.retain({'source_sha256': sha, 'observed_at': '2026-12-15T00:00:00Z'})
        self.assertEqual(original.read_bytes(), b'kept')


if __name__ == '__main__':
    unittest.main()
