"""Fixed builder boundaries; no service imports, Root, sender or machine reads."""
from pathlib import Path
import ast
import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('current_report_build', ROOT/'tools/r55_current_report_assemble.py')
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
M = json.loads(B.MANIFEST.read_bytes())
HELPER = B.HELPER.read_bytes(); ADDON = B.ADDON.read_bytes()
SYNTHETIC = b'''import hashlib
RI_SCHEMA = 'OLD_SYNTHETIC'
def frontpage_research_operating_v1(report):
    return 'OLD_SYNTHETIC'
def preserved_history():
    return 'DO_NOT_REWRITE'
def collect_snapshot(root, observed):
    nodes, node_source = witnessed(_read_projection, root, '14_ledgers/latest_node_state.json', observed)
    result = {'research_operating_v1':{},'source_watermarks':{},'current_state':{},'source_observed_at':observed}
    result['source_identity'] = digest(result['source_watermarks'])
    return result
'''


class FixedReportBuild(unittest.TestCase):
    def test_source_pins_and_fixed_outputs_are_explicit_not_deployment(self):
        self.assertEqual(B.pin(HELPER), M['git_inputs']['capacity_reader']['pin'])
        self.assertEqual(B.pin(ADDON), M['git_inputs']['addon']['pin'])
        self.assertEqual(M['external_dependency_state'], 'EXTERNAL_PINNED_ORIGINAL')
        self.assertEqual(M['outputs']['snapshot']['sha256'], '22cb8ee69f3c59b09069c837992d79ed67c90c3d5643e8fb0fcff1239c01061a')
        self.assertEqual(M['outputs']['spec']['sha256'], '9cd54566f871f606c9909f876e92277766efff64162c2c0a1d44b8762161923c')
        self.assertNotEqual(B.pin((ROOT/'runtime/hub/reporting_snapshot.py').read_bytes()), M['external_five']['reporting_snapshot.py'])

    def test_missing_or_wrong_external_originals_refuse_before_construction(self):
        with patch.object(B, 'compose_snapshot', side_effect=AssertionError('construction before pins')):
            with self.assertRaisesRegex(ValueError, 'COMPLETE_EXTERNAL_FIVE'):
                B.build({}, HELPER, ADDON, b'', M)
            bad = {name:b'OLD_REPOSITORY_SNAPSHOT_IS_NOT_CURRENT' for name in M['external_five']}
            with self.assertRaisesRegex(ValueError, 'EXTERNAL_FIVE_PIN'):
                B.build(bad, HELPER, ADDON, b'', M)

    def test_recipe_preserves_history_and_removes_only_future_worker_read(self):
        result = B.compose_snapshot(SYNTHETIC, HELPER, ADDON)
        self.assertEqual(result, B.compose_snapshot(SYNTHETIC, HELPER, ADDON))
        tree = ast.parse(result); objects = {n.name:n for n in tree.body if isinstance(n, ast.FunctionDef)}
        old = next(n for n in ast.parse(SYNTHETIC).body if isinstance(n, ast.FunctionDef) and n.name=='preserved_history')
        self.assertEqual(ast.dump(old, include_attributes=False), ast.dump(objects['preserved_history'], include_attributes=False))
        collect = ast.unparse(objects['collect_snapshot'])
        self.assertNotIn('latest_node_state.json', collect)
        self.assertIn('current_mini_hub_v1', collect)
        engine = ast.unparse(objects['_current_engine'])
        self.assertIn("gate['valid_until']", engine)
        self.assertIn("gate['account_gate'].get('live_enabled') is not False", engine)
        self.assertIn("heartbeat['new_entries_allowed']", engine)
        self.assertNotIn('subprocess', engine)

    def test_changed_boundaries_or_actor_refuse_even_with_optimization(self):
        for snapshot, helper, addon, reason in (
            (SYNTHETIC.replace(b'RI_SCHEMA', b'OTHER_SCHEMA'), HELPER, ADDON, 'READER_BOUNDARY'),
            (SYNTHETIC, HELPER.replace(b'RI_PRODUCER = "local-01-qfthin"', b'RI_PRODUCER = "wrong"'), ADDON, 'OLD_READER_ACTOR'),
            (SYNTHETIC, HELPER, ADDON.replace(b"'per_identity':receipts.get('per_identity',{}),", b'UNKNOWN'), 'MISSING_CAPACITY_GUARD')):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                B.compose_snapshot(snapshot, helper, addon)

    def test_symlink_input_refuses_and_cli_requires_all_arguments(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); (root/'physical.py').write_bytes(b'SYNTHETIC')
            (root/'alias.py').symlink_to(root/'physical.py')
            self.assertEqual(B.physical_read(root/'physical.py'), b'SYNTHETIC')
            with self.assertRaisesRegex(ValueError, 'PHYSICAL_INPUT'):
                B.physical_read(root/'alias.py')
        with self.assertRaises(SystemExit), patch.object(B, 'physical_read', side_effect=AssertionError('read before args')):
            B.main([])


if __name__ == '__main__':
    unittest.main(verbosity=2)
