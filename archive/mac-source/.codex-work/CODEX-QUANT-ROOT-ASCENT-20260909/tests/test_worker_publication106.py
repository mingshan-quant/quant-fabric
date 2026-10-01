import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

BASE = Path(__file__).resolve().parents[1]


class Publication(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        gate = types.ModuleType('worker_dispatch_gate')
        gate.evaluate_worker_dispatch = lambda *a, **k: {'dispatch_eligible':True}
        spec = importlib.util.spec_from_file_location('publication',BASE/'research/publish_worker_v106.py')
        self.mod = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,worker_dispatch_gate=gate):
            spec.loader.exec_module(self.mod)
        self.mod.ROOT = self.root
        self.mod.DELIVERY = self.root/'delivery'
        self.mod.STAGE = self.root/'delivery/worker-v106'
        for name in ('00_root_seed','delivery/worker-v106','delivery/research','11_packages/local-worker-client_windows_v1'):
            (self.root/name).mkdir(parents=True,exist_ok=True)
        (self.root/'00_root_seed/current_root_package.json').write_text('{}')
        self.pack = self.root/'11_packages'
        self.source = self.pack/'local-worker-client_windows_v1'
        (self.source/'local_worker_client.py').write_text('VERSION=105\n')
        (self.source/'qf_research_cashflow.py').write_text('VALUE=105\n')
        (self.source/'qf_original_export_recovery.py').write_text('OLD=True\n'.replace('\n','\n'))
        (self.source/'qf_original_export_audit.py').write_text('OLD=True\n'.replace('\n','\n'))
        (self.source/'unrelated.py').write_text('KEEP=True\n')
        (self.pack/'local-worker-client_windows_v1.zip').write_bytes(b'old-archive')
        (self.pack/'local-worker-client_windows_v1_manifest.json').write_text('{}')
        data = {'local_worker_client.py':b'VERSION=106\n','qf_research_cashflow.py':b'VALUE=106\n',
                'new_recovery.py':b'NEW=True\n'}
        sha = lambda raw:hashlib.sha256(raw).hexdigest()
        manifest = {'files':[{'path':k,'sha256':sha(v)} for k,v in data.items()]}
        staged = self.mod.STAGE
        with zipfile.ZipFile(staged/'local-worker-client_windows_v1_v106.zip','w') as archive:
            for name,raw in data.items():
                archive.writestr(name,raw)
        (staged/'local-worker-client_windows_v1_v106_manifest.json').write_text(json.dumps(manifest))
        bases = {'worker-v105/qf_original_export_recovery.py':self.mod.sha(self.source/'qf_original_export_recovery.py'),
            'worker-v105/qf_original_export_audit.py':self.mod.sha(self.source/'qf_original_export_audit.py'),
            'worker-v105/local_worker_client.py':self.mod.sha(self.source/'local_worker_client.py'),
            'worker-v105/qf_research_cashflow.py':self.mod.sha(self.source/'qf_research_cashflow.py'),
            'worker-v105/local-worker-client_windows_v1_v105.zip':self.mod.sha(self.pack/'local-worker-client_windows_v1.zip'),
            'worker-v105/local-worker-client_windows_v1_v105_manifest.json':self.mod.sha(self.pack/'local-worker-client_windows_v1_manifest.json')}
        receipt = dict(cas_bases=bases,package_sha256=self.mod.sha(staged/'local-worker-client_windows_v1_v106.zip'),
            manifest_sha256=self.mod.sha(staged/'local-worker-client_windows_v1_v106_manifest.json'),manifest_identity_sha256='synthetic')
        (staged/'CAS_RECEIPT.json').write_text(json.dumps(receipt))

    def test_atomic_publication(self):
        self.mod.main()
        self.assertEqual((self.source/'new_recovery.py').read_text(),'NEW=True\n')
        self.assertEqual((self.source/'unrelated.py').read_text(),'KEEP=True\n')

    def test_partial_failure_restores_and_removes_only_new_members(self):
        before = {str(p.relative_to(self.pack)):p.read_bytes() for p in self.pack.rglob('*') if p.is_file()}
        original = self.mod.atomic
        calls = []
        def fail_once(path,raw):
            calls.append(path)
            if len(calls) == 4:
                raise OSError('synthetic_publication_failure')
            return original(path,raw)
        with patch.object(self.mod,'atomic',fail_once),self.assertRaises(OSError):
            self.mod.main()
        after = {str(p.relative_to(self.pack)):p.read_bytes() for p in self.pack.rglob('*')
                 if p.is_file() and p.name != '.worker_package_publication.lock'}
        self.assertEqual(before,after)
        self.assertFalse((self.source/'new_recovery.py').exists())

    def test_busy_worker_blocks_without_preimage_or_mutation(self):
        self.mod.evaluate_worker_dispatch = lambda *a,**k:{'dispatch_eligible':False,'blockers':['busy']}
        with self.assertRaises(ValueError):
            self.mod.main()
        self.assertEqual(list((self.mod.DELIVERY/'research').iterdir()),[])
        self.assertEqual((self.source/'local_worker_client.py').read_text(),'VERSION=105\n')


if __name__ == '__main__':
    unittest.main()

