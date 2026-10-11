"""Same narrow R2 preparation failure and cross-parent shell safety fixtures."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import targets
import prepare_publication as prep
import shell_pair

u, BASE = targets.upgrade, targets.BASE


def load_r2_prepare():
    path = BASE/'prepare_publication.py'
    module = importlib.util.module_from_spec(importlib.util.spec_from_file_location('old_prepare_r2', path))
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


class TargetTests(unittest.TestCase):
    def setUp(self):
        (HERE/'scratch').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=HERE/'scratch')
        self.root = Path(self.temp.name).resolve()
        self.live = self.root/'10_scripts'
        self.live.mkdir()
        baseline = self.root/'baseline'
        baseline.mkdir()
        self.definition = json.loads((BASE/'DEFINITION.json').read_bytes())
        self.definition['targets'] = dict(targets.TARGETS)
        repo = HERE.parent.parent.parent
        origin = repo/'.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/integration-20261007/report-r14/evidence/report-legacy-json-types-r14-20261007/candidate'
        old = {}
        for name in u.p.NAMES:
            (self.live/name).write_bytes(b'# inert legacy\n')
            old[name] = u.pin((self.live/name).read_bytes())
            (baseline/name).write_bytes((origin/name).read_bytes())
        first = {'schema': 'quant-fabric/report-closure-first-migration/1',
                 'scope': 'BOUNDED_DAILY_ENGINEERING_CANDIDATE', 'task_id': 'R3_TARGET_FIXTURE',
                 'old': old, 'new': self.definition['bridge_spec']['old']}
        u.p.publish(self.live, baseline, first)
        current = u.capture_current(self.live)
        self.definition['previous_spec_id'] = current['spec_id']
        self.definition['previous_wrapper_pin'] = current['entry']
        self.shell = self.root/targets.TARGETS['shell_relative']
        self.shell.parent.mkdir(parents=True)
        self.old = (BASE/'old.daily_report_deliver_existing.sh').read_bytes()
        self.new = (BASE/'new.daily_report_deliver_existing.sh').read_bytes()
        self.shell.write_bytes(self.old)
        self.shell.chmod(0o750)

    def tearDown(self):
        self.temp.cleanup()

    def prepared(self):
        return prep.prepare(self.live, self.definition)

    def published(self):
        receipt = self.prepared()
        u.publish(self.live, BASE/'candidate', receipt['publication_spec'])
        return receipt

    def test_exact_r2_counterexample_then_r3_different_parent_no_guess_created(self):
        before = u.capture_current(self.live)
        with self.assertRaises(FileNotFoundError):
            load_r2_prepare().prepare(self.live, self.definition)
        receipt = self.prepared()
        self.assertEqual(receipt['shell_target_binding']['target'], str(self.shell))
        self.assertEqual(u.capture_current(self.live), before)
        self.assertFalse((self.live/self.shell.name).exists())
        self.assertEqual(self.shell.read_bytes(), self.old)

    def test_real_layout_apply_idempotent_and_original_full_recovery(self):
        receipt = self.published()
        for _ in range(2):
            shell_pair.pair(self.live, self.definition, receipt, 'apply')
            self.assertEqual(self.shell.read_bytes(), self.new)
        self.assertEqual(self.shell.stat().st_mode & 0o777, 0o750)
        self.assertFalse((self.live/self.shell.name).exists())
        u.recover(self.live, receipt['publication_spec'])
        shell_pair.pair(self.live, self.definition, receipt, 'restore')
        self.assertEqual(self.shell.read_bytes(), self.old)
        self.assertEqual(u.capture_current(self.live)['closure'], self.definition['bridge_spec']['old'])

    def test_leaf_alias_rejected_prepare_and_pair(self):
        receipt = self.published()
        other = self.shell.with_name('real-original.sh')
        self.shell.rename(other)
        self.shell.symlink_to(other)
        def capture():
            target = targets.ShellTarget(self.shell)
            try:
                return target.capture(self.definition['shell_old_pin'])
            finally:
                target.close()
        for operation in (capture,
                          lambda: shell_pair.pair(self.live, self.definition, receipt, 'apply')):
            with self.assertRaises((ValueError, OSError)):
                operation()
        self.assertEqual(other.read_bytes(), self.old)

    def test_ancestor_alias_rejected_without_following_or_creating_guessed_path(self):
        original = self.shell.parent.with_name('original-scripts')
        self.shell.parent.rename(original)
        self.shell.parent.symlink_to(original, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            self.prepared()
        self.assertEqual((original/self.shell.name).read_bytes(), self.old)
        self.assertFalse((self.live/self.shell.name).exists())

    def test_foreign_parent_replaced_after_prepare_refused(self):
        receipt = self.published()
        original = self.shell.parent.with_name('retained-scripts')
        self.shell.parent.rename(original)
        self.shell.parent.mkdir()
        self.shell.write_bytes(self.old)
        self.shell.chmod(0o750)
        with self.assertRaisesRegex(ValueError, 'SHELL_PREPARED_PARENT_CHANGED'):
            shell_pair.pair(self.live, self.definition, receipt, 'apply')
        self.assertEqual(self.shell.read_bytes(), self.old)
        self.assertEqual((original/self.shell.name).read_bytes(), self.old)

    def test_hardlink_and_changed_definition_refused(self):
        os.link(self.shell, self.shell.with_name('second-name'))
        with self.assertRaisesRegex(ValueError, 'SHELL_SINGLE_REGULAR_BOUND'):
            self.prepared()
        definition = copy.deepcopy(self.definition)
        definition['targets']['shell_relative'] = '10_scripts/daily_report_deliver_existing.sh'
        with self.assertRaisesRegex(ValueError, 'EXACT_TARGET_DEFINITION_REQUIRED'):
            prep.prepare(self.live, definition)

    def test_unknown_bytes_and_original_object_replacement_refused(self):
        receipt = self.published()
        self.shell.write_bytes(b'# newer unknown source\n')
        with self.assertRaisesRegex(ValueError, 'PAIR_SHELL_CAS_CONFLICT'):
            shell_pair.pair(self.live, self.definition, receipt, 'apply')
        replacement = self.shell.with_name('replacement')
        replacement.write_bytes(self.old)
        replacement.chmod(0o750)
        replacement.replace(self.shell)
        with self.assertRaisesRegex(ValueError, 'PAIR_ORIGINAL_SHELL_OBJECT_CHANGED'):
            shell_pair.pair(self.live, self.definition, receipt, 'apply')
        self.assertEqual(self.shell.read_bytes(), self.old)

    def test_report_lock_replaced_refused_without_shell_write(self):
        receipt = self.published()
        lock = self.live/'.qf-report-closure/entry.lock'
        replacement = lock.with_name('replacement.lock')
        replacement.write_bytes(b'')
        replacement.replace(lock)
        with self.assertRaisesRegex(ValueError, 'PAIR_LOCK_BINDING'):
            shell_pair.pair(self.live, self.definition, receipt, 'apply')
        self.assertEqual(self.shell.read_bytes(), self.old)

    def test_atomic_rename_uses_held_foreign_directory_descriptors(self):
        receipt = self.published()
        original = targets.os.replace
        seen = []
        def check(src, dst, **kwargs):
            seen.append((src, dst, kwargs))
            self.assertEqual(dst, self.shell.name)
            self.assertEqual(kwargs['src_dir_fd'], kwargs['dst_dir_fd'])
            self.assertEqual(os.fstat(kwargs['dst_dir_fd']).st_ino, self.shell.parent.stat().st_ino)
            return original(src, dst, **kwargs)
        with patch.object(targets.os, 'replace', check):
            shell_pair.pair(self.live, self.definition, receipt, 'apply')
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.shell.read_bytes(), self.new)


if __name__ == '__main__':
    unittest.main(verbosity=2)
