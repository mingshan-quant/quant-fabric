"""Existing snapshot capability only, synthetic temp corpus; no Worker dispatch."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'delivery/runtime/worker'))
spec = importlib.util.spec_from_file_location('observed_snapshot', ROOT / 'inputs/qf_factory_maintenance_snapshot.py')
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)


class ReadScopeTests(unittest.TestCase):
    def collect(self, base):
        evidence = {'roots': [], 'pages': [], 'discoveries': [], 'coverage': {
            'entries_observed': 0, 'content_bytes_read': 0, 'originals_returned': 0,
            'gaps': [], 'scope_complete': False, 'enumeration_complete': False}}
        with patch.object(snapshot, 'ROOTS', (base / 'maintenance', base / 'onboarding')), \
             patch.object(snapshot.guarded, '_windows_path'):
            snapshot._collect(evidence, lambda: None)
        return evidence

    def test_fixed_handoff_root_has_safe_read_capability_without_commands(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            (base / 'maintenance').mkdir(); (base / 'onboarding').mkdir()
            path = base / 'onboarding' / 'a.txt'; path.write_bytes(b'OK\n')
            evidence = self.collect(base)
            rows = [x for x in evidence['discoveries'] if x.get('root_id') == 1 and x.get('state') == 'ORIGINAL_READ']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['original_text'], 'OK\n')
            self.assertEqual(path.read_bytes(), b'OK\n')

    def test_secret_and_hardlink_do_not_turn_full_pack_into_success(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            (base / 'maintenance').mkdir(); (base / 'onboarding').mkdir()
            (base / 'onboarding' / 'token.txt').write_bytes(b'SYNTHETIC_SECRET_NOT_RETURNED')
            path = base / 'onboarding' / 'a.txt'; path.write_bytes(b'OK\n')
            os.link(path, base / 'onboarding' / 'b.txt')
            evidence = self.collect(base)
            self.assertEqual(evidence['coverage']['originals_returned'], 0)
            self.assertFalse(evidence['coverage']['scope_complete'])
            self.assertIn('SECRET_METADATA_ONLY', [x['reason'] for x in evidence['coverage']['gaps']])
            self.assertIn('hardlink_rejected', [x['reason'] for x in evidence['coverage']['gaps']])
            self.assertTrue(all(not x['content_opened'] for x in evidence['discoveries']))

    def test_missing_root_is_gap_not_evidence_of_full_pack(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root); (base / 'maintenance').mkdir()
            evidence = self.collect(base)
            self.assertFalse(evidence['coverage']['scope_complete'])
            self.assertEqual(evidence['roots'][1]['state'], 'MISSING')


if __name__ == '__main__':
    unittest.main(verbosity=2)
