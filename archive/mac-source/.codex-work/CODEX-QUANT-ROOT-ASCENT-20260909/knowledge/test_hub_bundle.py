import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import stage_hub_bundle as bundle
import test_observer_knowledge_projection as fixtures


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ProjectionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.stage = self.root / 'bundle'
        self.receipt = bundle.build(self.stage)
        self.scripts = self.stage / '10_scripts'

    def command(self, *args):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(self.scripts))
        return subprocess.run([sys.executable, '-B', *args], cwd=self.root,
                              env=env, capture_output=True, text=True, timeout=8)

    def test_clean_installed_layout_apply_readback_dedup(self):
        for name in bundle.MODULES:
            (self.root / (name + '.py')).write_text('raise RuntimeError("WRONG_GENERIC_IMPORT")\n')
        command = (str(self.scripts / 'observer_knowledge_projection.py'), '--root', str(self.root), '--apply')
        first = self.command(*command)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(json.loads(first.stdout)['status'], 'UPDATED')
        second = self.command(*command)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(json.loads(second.stdout)['status'], 'DEDUP_NOOP')
        self.assertEqual(fixtures.k.current_publication(self.fixture.out)[1]['revision'], 2)

    def test_dependency_imports_no_generic_or_report_code(self):
        for row in self.receipt['files']:
            raw = (self.stage / row['target']).read_bytes()
            self.assertEqual(bundle.sha(raw), row['sha256'])
            tree = ast.parse(raw)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn(node.module, bundle.MODULES)
                if isinstance(node, ast.Import):
                    self.assertTrue(all(n.name not in bundle.MODULES for n in node.names))
        code = ('import sys; import observer_knowledge_projection; '
                'import qf_knowledge_publication.publisher; import qf_knowledge_publication.reader; '
                'assert not {"publication_contract", "remote_handoff_reader", "marker_candidate"}.intersection(sys.modules); '
                'print("ISOLATED_IMPORT_PASS")')
        result = self.command('-c', code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'ISOLATED_IMPORT_PASS')

    def test_namespaced_publisher_default_failclosed_no_auth(self):
        result = self.command('-m', 'qf_knowledge_publication.publisher', '--manifest',
                              str(self.fixture.out / 'publication.json'))
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report['status'].startswith('EXTERNAL_ACCOUNT_GAP'))
        self.assertTrue(report['projection_valid'])
        self.assertFalse(report['published'])

    def test_builder_reproducible_and_observer_untouched(self):
        before = (bundle.HERE.parent / 'candidate/observer_candidate_bridge.py').read_bytes()
        self.assertEqual(self.receipt, bundle.build(self.stage))
        self.assertEqual(bundle.BASE_SHA, self.receipt['observer_base_sha256'])
        self.assertEqual(self.receipt['files'], bundle.frozen_manifest()['files'])
        self.assertEqual(before, (bundle.HERE.parent / 'candidate/observer_candidate_bridge.py').read_bytes())

    def test_historical_patch_reconstructs_exact_frozen_identity(self):
        before, after, patch = bundle.historical_patch()
        frozen = bundle.frozen_manifest()
        self.assertEqual(bundle.sha(before.encode()), frozen['observer_base_sha256'])
        self.assertEqual(bundle.sha(after.encode()), frozen['observer_staged_result_sha256'])
        self.assertEqual(bundle.sha(patch.encode()), frozen['observer_hook_sha256'])
        self.assertEqual((self.stage / 'observer_epilogue.patch').read_text(), patch)

    def test_unexpected_base_rejected_before_output_exists(self):
        bad = self.root / 'unexpected-base.txt'
        bad.write_bytes(bundle.HISTORICAL_BASE.read_bytes() + b'\n# changed\n')
        out = self.root / 'rejected-build'
        with self.assertRaisesRegex(ValueError, 'OBSERVER_HOOK_REBASE_REQUIRED'):
            bundle.build(out, observer_base=bad)
        self.assertFalse(out.exists())
        with self.assertRaisesRegex(ValueError, 'OBSERVER_HOOK_REBASE_REQUIRED'):
            bundle.build(out, observer_base=bundle.HERE.parent / 'candidate/observer_candidate_bridge.py')
        self.assertFalse(out.exists())

    def test_frozen_release_cannot_be_regenerated(self):
        paths = [bundle.FROZEN_STAGE / row['target'] for row in bundle.frozen_manifest()['files']]
        paths += [bundle.FROZEN_STAGE / 'bundle_manifest.json', bundle.HERE / 'observer_epilogue.patch']
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
        for dest in (bundle.FROZEN_STAGE, bundle.FROZEN_STAGE / 'nested'):
            with self.assertRaisesRegex(ValueError, 'FROZEN_STAGE_WRITE_FORBIDDEN'):
                bundle.build(dest)
        report = bundle.verify_frozen()
        self.assertFalse(report['written'])
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths])

    def test_default_builder_cli_only_verifies(self):
        result = self.command(str(bundle.HERE / 'stage_hub_bundle.py'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'FROZEN_RELEASE_VERIFIED')

    def test_stage_outside_owned_scope_rejected(self):
        with self.assertRaisesRegex(ValueError, 'LOCAL_KNOWLEDGE_STAGE_ONLY'):
            bundle.build('/tmp/not-owned-knowledge')


if __name__ == '__main__':
    unittest.main()
