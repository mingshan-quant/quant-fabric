"""Real closed originals, with explicit synthetic overlays in negative cases."""
import ast
import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from replay_support import INPUTS, HERE, LIVE, R2, SOURCE_ID, code, forbidden, original_report, verify_originals


class LiveCompatibility(unittest.TestCase):
    def setUp(self):
        self.report = original_report()
        self.end = self.report['window']['end']
        self.md = (INPUTS / 'report-originals/revisions/0001.md').read_bytes()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def folder(self, module, alias=True):
        folder = module.directory(self.root, module.stamp(self.end))
        if folder.exists(): shutil.rmtree(folder)
        shutil.copytree(INPUTS / 'report-originals', folder)
        if alias: (folder / 'delivery_message.md').write_bytes(self.md)
        return folder

    def test_package_pointer_seal_revision_delivery_exact_identity(self):
        m = verify_originals(); self.assertEqual(sum(f['bytes'] for f in m['files']), 306525)
        pointer = json.loads((INPUTS / 'report-originals/current.json').read_bytes())
        delivery = json.loads((INPUTS / 'report-originals/delivery.json').read_bytes())
        self.assertEqual(pointer['source_identity'], SOURCE_ID)
        self.assertEqual(delivery['source_identity'], SOURCE_ID)
        self.assertEqual(delivery['artifact']['md_sha256'], hashlib.sha256(self.md).hexdigest())
        self.assertIsNone(delivery['transport_receipt']['verified'])
        self.assertIsNone(delivery['transport_receipt']['delivered'])

    def test_live_and_pr8_sealed_md_exact_but_snapshot_source_not_identical(self):
        for version in ('live', 'pr8'):
            with code(version) as r:
                self.assertEqual(r.render_markdown(self.report).encode(), self.md)
                self.assertIsNotNone(r.read_ready(self.folder(r), r.stamp(self.end)))
        self.assertNotEqual((LIVE / 'reporting_snapshot.py').read_bytes(), (HERE / 'pr8-source/reporting_snapshot.py').read_bytes())

    def test_r2_existing_getter_accepts_actual_bound_delivery_and_rejects_missing_copy(self):
        with code('r2') as r:
            self.assertNotEqual(r.render_markdown(self.report).encode(), self.md)
            self.assertIsNotNone(r.read_ready(self.folder(r), r.stamp(self.end)))
            self.assertIsNone(r.read_ready(self.folder(r, alias=False), r.stamp(self.end)))

    def test_r3_direct_old_json_to_md_exact_with_original_getter(self):
        with code('r3') as r:
            self.assertEqual(r.render_markdown(self.report).encode(), self.md)
            self.assertIsNotNone(r.read_ready(self.folder(r, alias=False), r.stamp(self.end)))

    def test_generate_existing_real_seal_no_recollection_no_revision_no_send(self):
        with code('r3') as r:
            folder = self.folder(r)
            before = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
            result = r.generate(self.root, end=self.end, now='2026-10-04T01:12:08Z', collector=forbidden)
            self.assertEqual(result, self.report)
            self.assertEqual(result['revision'], 1)
            for name, body in before.items(): self.assertEqual((folder / name).read_bytes(), body)
            self.assertFalse((folder / 'revisions/0002.json').exists())

    def test_byte_drift_and_identity_drift_fail_closed(self):
        with code('r3') as r:
            for name in ['revisions/0001.json', 'revisions/0001.md', 'seal.json']:
                folder = self.folder(r); p = folder / name; p.write_bytes(p.read_bytes() + b'\nSYNTHETIC_DRIFT')
                self.assertIsNone(r.read_ready(folder, r.stamp(self.end)), name)
            folder = self.folder(r); pointer = json.loads((folder / 'current.json').read_bytes())
            pointer['source_identity'] = 'SYNTHETIC_WRONG'; (folder / 'current.json').write_text(json.dumps(pointer))
            self.assertIsNone(r.read_ready(folder, r.stamp(self.end)))

    def test_pointer_traversal_rejected(self):
        with code('r3') as r:
            folder = self.folder(r); p = json.loads((folder / 'current.json').read_bytes())
            p['json']['path'] = '../SYNTHETIC.json'; (folder / 'current.json').write_text(json.dumps(p))
            self.assertIsNone(r.read_ready(folder, r.stamp(self.end)))

    def test_r3_new_owner_layer_keeps_r2_presentation(self):
        report = copy.deepcopy(self.report)
        # Synthetic disconnected observation overlay, not a new business fact.
        report['owner_evidence'] = {'facts': [], 'SYNTHETIC_OFFLINE': True}
        rendered = []
        for version in ('r2', 'r3'):
            with code(version) as r: rendered.append(r.render_markdown(report))
        self.assertEqual(*rendered)

    def test_fact_identity_unchanged_and_true_synthetic_fact_remains_material(self):
        hashes = []
        for version in ('live', 'pr8', 'r2', 'r3'):
            with code(version) as r: hashes.append(r.closed_fact_identity(self.report))
        self.assertEqual(len(set(hashes)), 1)
        with code('r3') as r:
            changed = copy.deepcopy(self.report)
            changed['owner_evidence'] = {'facts': [{'id': 'SYNTHETIC', 'category': 'owner_action', 'scope': 'SYNTHETIC_BOUND_SCOPE',
                'event_at': self.end, 'status': 'SOURCE_REPORTED', 'value': 'SYNTHETIC_ONLY',
                'period': 'CLOSED_WINDOW_SOURCE_REPORTED_FACT'}]}
            self.assertNotEqual(r.closed_fact_identity(changed), r.closed_fact_identity(self.report))

    def test_only_two_display_functions_changed_no_getter_or_fact_guard_delta(self):
        a, b = [ast.parse(p.read_text()) for p in [R2 / 'operating_report.py', HERE / 'candidate/operating_report.py']]
        fn = lambda tree: {n.name: ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)}
        x, y = fn(a), fn(b); self.assertEqual(x.keys(), y.keys())
        self.assertEqual([n for n in x if x[n] != y[n]], ['_owner_first_screen', '_compact_operating_markdown'])


if __name__ == '__main__': unittest.main()
