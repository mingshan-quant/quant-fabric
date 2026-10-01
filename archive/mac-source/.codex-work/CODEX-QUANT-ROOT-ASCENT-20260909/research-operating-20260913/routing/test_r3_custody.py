"""Synthetic local filesystem tests; no shared worker or production writes."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('r3_candidate', B / 'r3_custody_snippet.py')
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


def require(ok, code):
    if not ok: raise ValueError(code)


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result: raise ValueError('duplicate_key_not_torn')
        result[k] = v
    return result


def read(path, limit, label):
    raw = path.read_bytes()
    require(len(raw) <= limit, 'size_limit')
    return raw


c.require = require
c.MAX_OUTPUT = 1024 * 1024
c.read_bounded = read
c.canonical_bytes = lambda v: json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
c.parse = lambda raw: json.loads(raw, object_pairs_hook=unique)


class CustodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=B / 'test-runtime', prefix='r3-')
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.path = self.root / 'evidence.json'
        self.original = b'{"synthetic_original":true}'
        (self.root / 'engine-output.json').write_bytes(self.original)
        self.lock = threading.Lock()
        self.verifier = Mock(return_value=({'synthetic_verified': True}, self.original))

    def recover(self, path=None):
        return c.read_derived_or_quarantine(path or self.path, verify_original=self.verifier,
                                            custody_guard=lambda: self.lock)

    def test_atomic_nooverwrite_same_and_conflicting_values(self):
        c.immutable(self.path, {'a': 1})
        raw = self.path.read_bytes()
        c.immutable(self.path, {'a': 1})
        with self.assertRaisesRegex(ValueError, 'immutable_custody_conflict'):
            c.immutable(self.path, {'a': 2})
        self.assertEqual(raw, self.path.read_bytes())
        self.assertEqual(list(self.root.glob('*.part-*')), [])

    def test_failed_fsync_never_publishes_final(self):
        with patch.object(c.os, 'fsync', side_effect=OSError('synthetic disk failure')):
            with self.assertRaises(OSError): c.immutable(self.path, {'a': 1})
        self.assertFalse(self.path.exists())
        self.assertEqual(list(self.root.glob('*.part-*')), [])

    def test_unsupported_hardlink_fails_closed_no_replace_fallback(self):
        with patch.object(c.os, 'link', side_effect=OSError('unsupported')):
            with self.assertRaises(OSError): c.immutable(self.path, {'a': 1})
        self.assertFalse(self.path.exists())

    def test_concurrent_different_writers_publish_one_complete_value(self):
        barrier = threading.Barrier(2); errors = []
        def write(value):
            barrier.wait()
            try: c.immutable(self.path, {'writer': value})
            except ValueError as exc: errors.append(str(exc))
        threads = [threading.Thread(target=write, args=(i,)) for i in (1, 2)]
        for t in threads: t.start()
        for t in threads: t.join(5); self.assertFalse(t.is_alive())
        self.assertIn(json.loads(self.path.read_bytes()), ({'writer': 1}, {'writer': 2}))
        self.assertEqual(len(errors), 1)
        # The winning writer may unlink its temporary hardlink while the loser
        # reads; rejecting that ctime change is also safe. Final bytes must stay whole.
        self.assertIn(errors[0], ('immutable_custody_conflict', 'custody_changed_during_read'))

    def test_stale_partial_is_not_promoted_or_treated_as_current(self):
        leftover = self.path.with_name('.evidence.json.part-old-crash')
        leftover.write_bytes(b'{')
        c.immutable(self.path, {'current': True})
        self.assertEqual(json.loads(self.path.read_bytes()), {'current': True})
        self.assertEqual(leftover.read_bytes(), b'{')

    def test_malformed_requires_valid_original_and_keeps_old_bytes(self):
        self.path.write_bytes(b'{')
        raw, ref = self.recover()
        self.assertIsNone(raw)
        self.assertFalse(self.path.exists())
        self.assertEqual(Path(ref['path']).read_bytes(), b'{')
        self.assertEqual(ref['sha256'], hashlib.sha256(b'{').hexdigest())
        self.assertFalse(ref['receipt_synthesized'])
        c.immutable(self.path, {'recovered_original': hashlib.sha256(self.original).hexdigest()})
        self.assertEqual(Path(ref['path']).read_bytes(), b'{')

    def test_invalid_original_does_not_quarantine_or_remove(self):
        self.path.write_bytes(b'{')
        self.verifier.side_effect = ValueError('original_invalid')
        with self.assertRaisesRegex(ValueError, 'original_invalid'): self.recover()
        self.assertEqual(self.path.read_bytes(), b'{')
        self.assertEqual(list(self.root.glob('*.quarantine-*')), [])

    def test_valid_json_failure_or_identity_conflict_never_rewritten(self):
        for raw in (b'{"status":"failed"}', b'{"task_id":"other"}', b'[]', b'null'):
            self.path.write_bytes(raw)
            self.assertEqual(self.recover(), (raw, None))
            self.assertEqual(self.path.read_bytes(), raw)
        self.verifier.assert_not_called()

    def test_duplicate_keys_are_semantic_conflict_not_torn_json(self):
        raw = b'{"a":1,"a":2}'; self.path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'duplicate_key_not_torn'): self.recover()
        self.assertEqual(self.path.read_bytes(), raw)
        self.verifier.assert_not_called()

    def test_binding_start_and_original_files_never_eligible(self):
        for name in ('binding.json', 'started.json', 'engine-output.json', 'pins.json'):
            p = self.root / name
            if not p.exists(): p.write_bytes(b'{')
            before = p.read_bytes()
            with self.assertRaisesRegex(ValueError, 'only_derived'): self.recover(p)
            self.assertEqual(p.read_bytes(), before)

    def test_delivery_quarantine_does_not_synthesize_hub_receipt(self):
        p = self.root / 'delivery.json'; p.write_bytes(b'{"upload":')
        raw, ref = self.recover(p)
        self.assertIsNone(raw)
        self.assertFalse(p.exists())
        self.assertFalse(ref['receipt_synthesized'])
        self.assertNotIn('stored', ref)

    def test_original_changed_after_verification_keeps_torn_file(self):
        self.path.write_bytes(b'{')
        def change():
            (self.root / 'engine-output.json').write_bytes(b'{"changed":true}')
            return {}, self.original
        self.verifier.side_effect = change
        with self.assertRaisesRegex(ValueError, 'original_changed'): self.recover()
        self.assertEqual(self.path.read_bytes(), b'{')

    def test_quarantine_collision_preserves_both_files(self):
        self.path.write_bytes(b'{')
        q = self.path.with_name(self.path.name + '.quarantine-' + hashlib.sha256(b'{').hexdigest())
        q.write_bytes(b'wrong bytes')
        with self.assertRaisesRegex(ValueError, 'quarantine_identity_conflict'): self.recover()
        self.assertEqual(self.path.read_bytes(), b'{')
        self.assertEqual(q.read_bytes(), b'wrong bytes')

    def test_crash_after_link_before_unlink_replays_idempotently(self):
        self.path.write_bytes(b'{')
        original_unlink = Path.unlink
        def stop(p, *a, **kw):
            if p == self.path: raise OSError('synthetic stop before unlink')
            return original_unlink(p, *a, **kw)
        with patch.object(Path, 'unlink', stop):
            with self.assertRaises(OSError): self.recover()
        self.assertTrue(self.path.exists())
        self.assertEqual(len(list(self.root.glob('*.quarantine-*'))), 1)
        raw, ref = self.recover()
        self.assertIsNone(raw)
        self.assertEqual(Path(ref['path']).read_bytes(), b'{')
        self.assertEqual(len(list(self.root.glob('*.quarantine-*'))), 1)

    def test_absence_after_quarantine_does_not_execute_or_build_anything(self):
        self.path.write_bytes(b'{'); self.recover()
        self.assertEqual(self.recover(), (None, None))
        self.assertFalse(self.path.exists())
        self.verifier.assert_called_once()

    def test_guard_is_held_during_original_verification(self):
        self.path.write_bytes(b'{')
        def verify():
            self.assertTrue(self.lock.locked())
            return {}, self.original
        self.verifier.side_effect = verify
        self.recover()

    def test_symlink_leaf_and_parent_fail_without_writing_target(self):
        outside = self.root / 'outside'; outside.mkdir()
        old = outside / 'old'; old.write_bytes(b'{')
        self.path.symlink_to(old)
        with self.assertRaisesRegex(ValueError, 'custody_link'): self.recover()
        self.assertEqual(old.read_bytes(), b'{')
        link = self.root / 'linked'; link.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'custody_link'):
            c.immutable(link / 'new.json', {'x': 1})
        self.assertFalse((outside / 'new.json').exists())


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(CustodyTests))
    report = {'scope': 'BUILDER_LOCAL_SYNTHETIC_CUSTODY_NOT_WINDOWS_POWER_LOSS_OR_ACCEPTANCE',
              'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'source_sha256': hashlib.sha256((B / 'r3_custody_snippet.py').read_bytes()).hexdigest(),
              'output': stream.getvalue(), 'production_changes': 0, 'engine_executions': 0}
    (B / 'r3-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(stream.getvalue())
    raise SystemExit(not result.wasSuccessful())
