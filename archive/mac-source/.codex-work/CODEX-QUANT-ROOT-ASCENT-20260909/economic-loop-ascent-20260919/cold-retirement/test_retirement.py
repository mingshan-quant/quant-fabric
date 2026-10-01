"""Synthetic local trees only. No Hub transport or production writes."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
import sys
from unittest.mock import patch

import retire as r

BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('archived_common', BASE.parent / 'hermes-upgrade/cold-archive/common.py')
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self.native_rename = r.rename_noreplace
        if not hasattr(os, 'listxattr'):
            # Mac synthetic fixtures have no xattrs; the frozen Linux helper is unchanged.
            adapter = patch.object(common, 'os', types.SimpleNamespace(**vars(os), listxattr=lambda *a, **k: []))
            adapter.start()
            self.addCleanup(adapter.stop)
        self.tmp = tempfile.TemporaryDirectory(prefix='fixture-', dir=BASE)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.hot, self.archive, self.receiver = [self.base / n for n in ('hot', 'archive', 'receiver')]
        self.hot.mkdir()
        self.archive.mkdir()
        (self.archive / 'scope.json').write_text('{}')
        self.keep = self.base / 'retained-sentinel'
        self.keep.write_text('DO NOT DELETE')
        self.support = self.base / 'review-support.json'
        self.support.write_text('{"synthetic_only":true}')
        self.blocked = set()
        self.probe = types.SimpleNamespace(
            inventory=common.inventory,
            git=lambda p, *a: (p / 'fixture-head').read_text(),
            consumers=lambda scope, name: {'clear': name not in self.blocked, 'target': name})
        sources = {}
        for name, head in r.OLD.items():
            path = self.hot / name
            path.mkdir()
            (path / 'fixture-head').write_text(head)
            (path / 'data').write_text('SYNTHETIC RELEASE')
            (path / 'external-link').symlink_to(self.keep)
            sources[name] = {'identity': r.identity(path), 'aggregate_sha256': common.inventory(path, content=True)['aggregate_sha256']}
        self.q = self.hot / '.cold-retirement-fixture'
        self.plan = {'operation': 'fixture', 'sources': sources, 'hot': str(self.hot),
            'receiver': str(self.receiver), 'quarantine': str(self.q), 'guard': {'root_services_rollback': 'unchanged'},
            'assets': {'synthetic_archive_full_index_restore': 'pinned'}, 'adoption_kind': 'MAIN_ONLY_NOT_ACCEPTANCE',
            'review_support': {str(self.support): r.digest(self.support)}, 'historical_recovery_entrypoints': ['SYNTHETIC']}
        for name, value in (('HOT', self.hot), ('ARCHIVE', self.archive), ('RECEIVER', self.receiver)):
            p = patch.object(r, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in (('guard', lambda c: self.plan['guard']),
                            ('assets', lambda *a, **kw: self.plan['assets']),
                            ('no_mounts', lambda paths: None), ('rename_noreplace', self.rename)):
            p = patch.object(r, name, value)
            p.start()
            self.addCleanup(p.stop)

    def rename(self, source, destination):
        if sys.platform == 'linux':
            return self.native_rename(source, destination)
        if os.path.lexists(destination):
            raise FileExistsError(destination)
        os.rename(source, destination)

    def run_retirement(self):
        return r.execute(self.plan, self.probe, None, authorized=True)

    def originals_intact(self):
        self.assertTrue(all((self.hot / name / 'data').is_file() for name in r.OLD))
        self.assertEqual(self.keep.read_text(), 'DO NOT DELETE')

    def test_success_manifest_before_rename_no_symlink_follow_and_replay(self):
        def checked_rename(source, destination):
            for filename in ('PURGE.json', 'MAIN-CUSTODY-ADOPTION.json'):
                self.assertTrue((self.receiver / 'fixture' / filename).is_file())
            self.assertEqual(self.q.stat().st_mode & 0o777, 0o700)
            self.rename(source, destination)
        with patch.object(r, 'rename_noreplace', checked_rename):
            result = self.run_retirement()
        self.assertTrue(all(result['source_absent'].values()))
        self.assertEqual(self.keep.read_text(), 'DO NOT DELETE')
        with patch.object(r, 'remove_named_tree', side_effect=AssertionError('second delete')):
            self.assertEqual(self.run_retirement()['status'], 'ALREADY_RETIRED_NO_DELETE')

    def test_no_authorization_no_effect(self):
        with self.assertRaisesRegex(RuntimeError, 'AUTHORIZATION'):
            r.execute(self.plan, self.probe, None)
        self.assertFalse(self.receiver.exists())
        self.originals_intact()

    def test_root_service_or_rollback_drift_blocks_before_rename(self):
        with patch.object(r, 'guard', return_value={'drift': True}), self.assertRaisesRegex(RuntimeError, 'GUARD_DRIFT'):
            self.run_retirement()
        self.originals_intact()

    def test_archive_or_history_drift_blocks_before_rename(self):
        with patch.object(r, 'assets', return_value={'changed': True}), self.assertRaisesRegex(RuntimeError, 'ARCHIVE_OR_HISTORY_DRIFT'):
            self.run_retirement()
        self.originals_intact()

    def test_full_source_content_drift_blocks_before_rename(self):
        (self.hot / next(iter(r.OLD)) / 'data').write_text('CHANGED')
        with self.assertRaisesRegex(RuntimeError, 'SOURCE_FULL_CONTENT_CHANGED'):
            self.run_retirement()
        self.assertFalse(self.q.exists())

    def test_source_head_drift_blocks_before_rename(self):
        (self.hot / next(iter(r.OLD)) / 'fixture-head').write_text('WRONG HEAD')
        with self.assertRaisesRegex(RuntimeError, 'OLD_HEAD_MISMATCH'):
            self.run_retirement()
        self.assertFalse(self.q.exists())

    def test_active_consumer_blocks_originals(self):
        self.blocked.add(next(iter(r.OLD)))
        with self.assertRaisesRegex(RuntimeError, 'CONSUMER_OR_UNKNOWN'):
            self.run_retirement()
        self.originals_intact()

    def test_consumer_appears_after_rename_retains_all_quarantine(self):
        def rename_and_activate(source, destination):
            self.rename(source, destination)
            self.blocked.add(str(destination.relative_to(self.hot)))
        with patch.object(r, 'rename_noreplace', rename_and_activate), self.assertRaisesRegex(RuntimeError, 'CONSUMER_OR_UNKNOWN'):
            self.run_retirement()
        self.assertTrue(all((self.q / name / 'data').is_file() for name in r.OLD))
        with self.assertRaisesRegex(RuntimeError, 'INCOMPLETE_REQUIRES_MAIN'):
            self.run_retirement()

    def test_second_rename_failure_is_locatable_no_delete(self):
        count = 0
        def failed(source, destination):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError('injected rename failure')
            self.rename(source, destination)
        with patch.object(r, 'rename_noreplace', failed), self.assertRaisesRegex(OSError, 'injected'):
            self.run_retirement()
        failure = r.read(self.receiver / 'fixture/FAILURE.json')
        self.assertEqual(sum(row['quarantine_exists'] for row in failure['sources'].values()), 1)
        self.assertEqual(sum(row['original_exists'] for row in failure['sources'].values()), 1)

    def test_partial_delete_failure_never_auto_resumes(self):
        def partial(quarantine, name, expected):
            (quarantine / name / 'data').unlink()
            raise OSError('injected partial delete')
        with patch.object(r, 'remove_named_tree', partial), self.assertRaisesRegex(OSError, 'partial delete'):
            self.run_retirement()
        self.assertTrue(list((self.receiver / 'fixture').glob('*DELETE_STARTED.json')))
        with patch.object(r, 'remove_named_tree', side_effect=AssertionError('second delete')):
            with self.assertRaisesRegex(RuntimeError, 'INCOMPLETE_REQUIRES_MAIN'):
                self.run_retirement()
        self.assertEqual(self.keep.read_text(), 'DO NOT DELETE')

    def test_adoption_write_failure_leaves_sources_intact(self):
        actual = r.durable
        def fail(path, data):
            if path.name == 'MAIN-CUSTODY-ADOPTION.json':
                raise OSError('injected adoption persistence failure')
            actual(path, data)
        with patch.object(r, 'durable', fail), self.assertRaisesRegex(OSError, 'adoption'):
            self.run_retirement()
        self.originals_intact()
        self.assertFalse(self.q.exists())

    def test_foreign_quarantine_is_not_touched(self):
        self.q.mkdir()
        (self.q / 'foreign').write_text('KEEP')
        with self.assertRaisesRegex(RuntimeError, 'QUARANTINE_ALREADY_EXISTS'):
            self.run_retirement()
        self.assertEqual((self.q / 'foreign').read_text(), 'KEEP')
        self.originals_intact()

    def test_recreated_source_blocks_completed_replay(self):
        self.run_retirement()
        source = self.hot / next(iter(r.OLD))
        source.mkdir()
        (source / 'new').write_text('KEEP NEW')
        with self.assertRaisesRegex(RuntimeError, 'REPLAY_SOURCE_REAPPEARED'):
            self.run_retirement()
        self.assertEqual((source / 'new').read_text(), 'KEEP NEW')

    def test_mount_guard_blocks_before_rename(self):
        with patch.object(r, 'no_mounts', side_effect=RuntimeError('SOURCE_OR_QUARANTINE_MOUNT')):
            with self.assertRaisesRegex(RuntimeError, 'MOUNT'):
                self.run_retirement()
        self.originals_intact()

    def test_own_staged_0755_receiver_narrowed_only(self):
        self.receiver.mkdir(mode=0o755)
        staged = self.receiver / 'staged-source.py'
        staged.write_text('SYNTHETIC STAGED SOURCE')
        staged.chmod(0o644)
        self.run_retirement()
        self.assertEqual(self.receiver.stat().st_mode & 0o777, 0o700)
        self.assertEqual(staged.stat().st_mode & 0o777, 0o644)
        purge = r.read(self.receiver / 'fixture/PURGE.json')
        self.assertIn('recorded_at', purge)
        self.assertIn('No unique history', purge['reason'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
