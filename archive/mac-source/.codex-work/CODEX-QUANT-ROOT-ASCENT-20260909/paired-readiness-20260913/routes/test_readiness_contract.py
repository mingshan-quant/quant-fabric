"""Real frozen input is quality-only. Temporary admission fixtures grant nothing."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

B = Path(__file__).resolve().parent
N = B.parent
OLD = N.parent / 'research-operating-20260913'
sys.path[:0] = [str(B / 'candidate/10_scripts'), str(N / 'hub/live/10_scripts'), str(N / 'worker/candidate')]
import worker_paired_readiness_contract as gate
import qf_paired_calibration as core


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.pkg = self.root / '11_packages' / gate.NAME
        self.pkg.mkdir(parents=True)
        self.worker = N / 'worker/candidate'
        for path in self.worker.iterdir():
            if path.suffix in {'.py', '.json'} and not path.name.startswith(('CAS_', 'local-worker-client')):
                shutil.copyfile(path, self.pkg / path.name)
        import qf_paired_readiness as proof
        self.names = proof.MODULES
        rows = [{'path': p.name, 'sha256': gate.sha(p.read_bytes())} for p in self.pkg.iterdir()]
        manifest = {'worker_version': 'V1.1.23.116', 'source_hash': gate.sha((self.pkg / 'local_worker_client.py').read_bytes()),
                    'package_hash': '1' * 64, 'download_url': 'https://47.239.19.85:18080/api/package/release.zip', 'files': rows}
        self.manifest = self.root / '11_packages' / (gate.NAME + '_manifest.json')
        self.manifest.write_text(json.dumps(manifest))
        private_raw = (OLD / 'private-publication/prepared-private-manifest.json').read_bytes()
        private = json.loads(private_raw)
        revision = gate.sha(private_raw)
        self.art = self.root / '11_packages/research_artifacts/private' / revision
        self.art.mkdir(parents=True)
        (self.art / 'manifest.json').write_bytes(private_raw)
        shutil.copyfile(OLD / 'paired/prepared' / private['filename'], self.art / private['filename'])
        (self.root / '10_scripts').mkdir()
        shutil.copyfile(self.pkg / 'qf_paired_calibration.py', self.root / '10_scripts/qf_paired_calibration.py')
        self.task = {'task_id': 'synthetic-hub-admission-no-dispatch', 'task_type': 'worker_paired_readiness',
            'target_node': 'local-01', 'require_worker_version': 'V1.1.23.116',
            'required_capabilities': ['worker_paired_readiness_v1'], 'params': {
                'schema': 'qf_worker_paired_readiness_v1', 'action': 'prove', 'engineering_only': True,
                'increment_economic_trial': False, 'model_calls': 0,
                'require_worker_identity': {'version': '1.1.23.116', 'source_hash': manifest['source_hash'],
                    'package_hash': manifest['package_hash'], 'manifest_identity_hash': gate.digest(manifest)},
                'module_sha256': {n: gate.sha((self.pkg / n).read_bytes()) for n in self.names},
                'synthetic_fixture_sha256': gate.sha((self.pkg / proof.FIXTURE).read_bytes()), 'max_seconds': 120,
                'private_input': {'url': 'https://47.239.19.85:18080/api/research-artifact/private/' + revision + '/' + private['filename'],
                                  'sha256': private['sha256'], 'bytes': private['bytes'], 'pins': private['pins']}}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_73_input_quality_no_calculation(self):
        with (patch.object(core, 'calculate', side_effect=AssertionError('outcome forbidden')),
              patch.object(core, '_leg', side_effect=AssertionError('cashflow forbidden'))):
            result = gate.validate_task(self.task, self.root)
        self.assertEqual(result['authority_class'], 'NON_ECONOMIC_ENGINEERING')
        self.assertEqual(result['economic_trial_increment'], 0)

    def test_payload_mutations_fail_closed(self):
        for change in (
            lambda t: t.update(target_node='local-02'),
            lambda t: t.update(require_worker_version='V1.1.23.115'),
            lambda t: t.update(required_capabilities=[]),
            lambda t: t.update(research_program_id='not-engineering'),
            lambda t: t['params'].update(increment_economic_trial=True),
            lambda t: t['params'].update(model_calls=1),
            lambda t: t['params'].update(max_seconds=1800),
            lambda t: t['params'].update(command='calculate real input'),
            lambda t: t['params']['private_input'].update(url=t['params']['private_input']['url'].replace('47.239.19.85', 'example.com')),
            lambda t: t['params']['private_input'].update(sha256='2' * 64),
            lambda t: t['params']['module_sha256'].update({'qf_paired_calibration.py': '2' * 64}),
            lambda t: t['params'].update(synthetic_fixture_sha256='2' * 64),
        ):
            task = copy.deepcopy(self.task)
            change(task)
            with self.subTest(task=task), self.assertRaises((ValueError, KeyError)):
                gate.validate_task(task, self.root)

    def test_mutated_private_bytes_rejected(self):
        path = next(self.art.glob('qf_research_artifact_*.json'))
        path.write_bytes(path.read_bytes() + b' ')
        with self.assertRaises(ValueError):
            gate.validate_task(self.task, self.root)

    def test_mutated_runtime_module_rejected(self):
        path = self.pkg / 'qf_paired_calibration.py'
        path.write_bytes(path.read_bytes() + b'\n# mutation\n')
        with self.assertRaisesRegex(ValueError, 'readiness_module_bytes'):
            gate.validate_task(self.task, self.root)


if __name__ == '__main__':
    unittest.main(verbosity=2)
