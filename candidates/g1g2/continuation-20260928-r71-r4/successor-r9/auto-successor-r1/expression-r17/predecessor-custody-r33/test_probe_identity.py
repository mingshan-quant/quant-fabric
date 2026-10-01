"""Synthetic capture mutations; subprocess is mocked, production is not contacted."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R32 = HERE.parent / 'settlement-effective-decisions-r32'


class CaptureIdentityTests(unittest.TestCase):
    def invoke(self, kind, mutation=None, rc=0):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            r32 = root / R32.name
            r33 = root / HERE.name
            originals = root / 'source/10_scripts'
            for folder in (r32, r33, originals):
                folder.mkdir(parents=True)
            for source in (R32 / 'installed_sources24.py', R32 / 'probe_sources24.py'):
                shutil.copyfile(source, r32 / source.name)
            for source in (HERE / 'probe_predecessor.py', HERE / 'research_development_finite_allocation.py'):
                shutil.copyfile(source, r33 / source.name)
            shutil.copyfile(HERE.parent / 'source/10_scripts/research_development_finite_allocation.py',
                            originals / 'research_development_finite_allocation.py')
            collector = r32 / 'probe_sources24.py' if kind == 'source' else r33 / 'probe_predecessor.py'
            spec = importlib.util.spec_from_file_location('_identity_test_' + kind, collector)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            paths = {'source': r32 / 'installed_sources24.py',
                     'candidate': r33 / 'research_development_finite_allocation.py',
                     'original': originals / 'research_development_finite_allocation.py',
                     'fence': r32 / 'probe_sources24.py', 'collector': collector}
            proof = ({'candidate_independently_accepted': False, 'registered': False, 'new_allocation': False}
                     if kind == 'source' else {'status': 'PASS_CANDIDATE_ON_REAL_ORIGINALS_ONLY'})
            out = json.dumps(proof).encode() if rc == 0 else b''

            def complete(args, **kwargs):
                self.assertIn('cloud-hub-01', args)
                if mutation:
                    target = paths[mutation]
                    target.write_bytes(target.read_bytes() + b'\n# simulated concurrent mutation\n')
                return subprocess.CompletedProcess(args, rc, out, b'synthetic')

            with patch.object(module.subprocess, 'run', side_effect=complete) as run, \
                    contextlib.redirect_stdout(io.StringIO()):
                module.main()
            self.assertEqual(run.call_count, 1)
            folder = r32 if kind == 'source' else r33
            receipt = next(folder.glob('*/receipt.json'))
            value = json.loads(receipt.read_bytes())
            self.assertEqual((receipt.parent / 'stdout.raw').read_bytes(), out)
            return value

    def test_source_stable_snapshot_pass(self):
        self.assertEqual(self.invoke('source')['status'], 'PASS_INSTALLED_SOURCE_IDENTITY_ONLY')

    def test_source_mutation_fails(self):
        value = self.invoke('source', 'source')
        self.assertFalse(value['source_unchanged'])
        self.assertEqual(value['status'], 'FAILURE_LOCAL_IDENTITY_CHANGED')

    def test_source_collector_mutation_fails(self):
        self.assertEqual(self.invoke('source', 'collector')['status'], 'FAILURE_LOCAL_IDENTITY_CHANGED')

    def test_source_failed_command_preserved(self):
        self.assertEqual(self.invoke('source', rc=1)['status'], 'FAILURE_PRESERVED')

    def test_predecessor_stable_snapshot_pass(self):
        self.assertEqual(self.invoke('predecessor')['status'], 'PASS_CANDIDATE_ON_REAL_ORIGINALS_ONLY')

    def test_predecessor_all_material_local_mutations_fail(self):
        for target in ('source', 'candidate', 'original', 'fence', 'collector'):
            with self.subTest(target=target):
                value = self.invoke('predecessor', target)
                self.assertEqual(value['status'], 'FAILURE_LOCAL_IDENTITY_CHANGED')
                self.assertFalse(all(value['local_identity_unchanged'].values()))

    def test_predecessor_failed_command_preserved(self):
        self.assertEqual(self.invoke('predecessor', rc=1)['status'], 'FAILURE_PRESERVED')


if __name__ == '__main__':
    unittest.main()
