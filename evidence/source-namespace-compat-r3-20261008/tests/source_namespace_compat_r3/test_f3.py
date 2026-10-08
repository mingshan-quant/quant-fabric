"""F3-only synthetic parser callbacks; never real acceptance or production."""
from pathlib import Path
import argparse
import importlib.util
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--r2-fixtures', default='/workspace/source-namespace-compat-r2-20261008')
SOURCE = HERE/'delivery/runtime/hub' if (HERE/'delivery').is_dir() else HERE.parents[1]/'runtime/hub'
parser.add_argument('--candidate-source', default=str(SOURCE))
ARGS, _ = parser.parse_known_args()
fixture = Path(ARGS.r2_fixtures)/'test_b1_successor.py'
if not fixture.is_file():
    fixture = Path(ARGS.r2_fixtures)/'tests/source_namespace_compat_r2/test_b1_successor.py'
spec = importlib.util.spec_from_file_location('fixed_r2_fixture', fixture)
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
b.t.SOURCE = Path(ARGS.candidate_source).resolve()

class F3Tests(unittest.TestCase):
    def setUp(self):
        self.f = b.SuccessorTests('test_whole40_and_current20_with_real_execution_records')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.c = self.f.c

    def signed_drift(self, stage, restoring=False, occurrence=1, namespace_target=False):
        f, c = self.f, self.c
        f.prepare()
        target = (c.sources if namespace_target else c.root/'10_scripts')/'research_material_projection.py'
        initial = target.read_bytes()
        fired, calls = [], []
        def signed(root, accepted, scope):
            expected = c.base if accepted == c.base_accept else c.overlay if accepted == c.new_accept else None
            self.assertEqual(scope, expected)
            if accepted == (c.base_accept if stage == 'base' else c.new_accept):
                calls.append(True)
                if len(calls) == occurrence:
                    fired.append(True)
                    target.write_bytes(initial + b'\n')
                    if restoring:
                        target.write_bytes(initial)
            return {'SYNTHETIC_PARSER_NOT_ACCEPTANCE': True}
        with f.authority(), patch.object(c.M, 'signed_receipt', side_effect=signed), patch.object(f.boot, 'signed_receipt', side_effect=signed):
            with self.assertRaisesRegex(ValueError, 'snapshot_changed|source_before_import'):
                c.M.resolve(c.root, c.policy)
        self.assertEqual(fired, [True])
        if occurrence <= 2:
            self.assertNotIn('native_cost_result_custody', sys.modules)

    def test_base_signature_changes_canonical24(self):
        self.signed_drift('base')

    def test_namespace_signature_changes_canonical24(self):
        self.signed_drift('namespace')

    def test_signature_write_and_restore_is_not_same_snapshot(self):
        self.signed_drift('base', restoring=True)

    def test_authorization_base_callback_changes_canonical24(self):
        self.signed_drift('base', occurrence=2)

    def test_final_namespace_callback_changes_canonical24(self):
        self.signed_drift('namespace', occurrence=3)

    def test_namespace_signature_changes_new40(self):
        self.signed_drift('namespace', namespace_target=True)

    def preparation_drift(self, trigger_role, restoring=False):
        f, c = self.f, self.c
        seed = f.seed()
        target = c.sources/'research_material_projection.py'
        initial = target.read_bytes()
        if trigger_role == 'new40':
            trigger = c.sources/list(c.overlay['execution_source_pins'])[-1]
        elif trigger_role == 'shared':
            trigger = c.sources/list(c.M.NAMESPACE_SHARED)[-1]
        elif trigger_role == 'descriptor':
            trigger = c.root/c.overlay['replacement_descriptors'][list(c.M.DESCRIPTORS)[-1]]['path']
        else:
            trigger = c.sources/'research_supply_migration.py'
        raw_file, fired = seed._namespace_raw_file, []
        def read(path, limit=1048576):
            raw = raw_file(path, limit)
            # Loader is read during validation, actual-source check, then final
            # finder.attest. Drift on the final read exercises finder removal.
            if Path(path) == trigger:
                seen.append(True)
            if Path(path) == trigger and not fired and (trigger_role != 'final_loader' or len(seen) == 4):
                fired.append(True)
                target.write_bytes(initial + b'\n')
                if restoring:
                    target.write_bytes(initial)
            return raw
        before, seen = tuple(sys.meta_path), []
        with patch.object(seed, '_namespace_raw_file', side_effect=read):
            with self.assertRaisesRegex(ValueError, 'snapshot_changed'):
                seed.prepare_namespace_loader(c.root, c.policy, c.base, c.base_ref, c.overlay)
        self.assertEqual(fired, [True])
        self.assertEqual(tuple(sys.meta_path), before)
        self.assertNotIn('native_cost_result_custody', sys.modules)

    def test_last_new40_read_changes_earlier_source(self):
        self.preparation_drift('new40')

    def test_last_shared_read_changes_earlier_source(self):
        self.preparation_drift('shared')

    def test_last_descriptor_read_changes_earlier_source(self):
        self.preparation_drift('descriptor')

    def test_preparation_write_and_restore_rejected(self):
        self.preparation_drift('shared', restoring=True)

    def test_final_loader_read_drift_removes_provisional_finder(self):
        self.preparation_drift('final_loader')

    def test_unchanged_real_loader_resolves_and_verifies_current20(self):
        self.f.test_whole40_and_current20_with_real_execution_records()

if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
