"""Closed candidate mapping and deterministic original-algorithm rebuild; no authority."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
class KSource(unittest.TestCase):
    def setUp(self):
        self.contract=load(ROOT/'tools/validate_k_published_source.py','k_contract')
        self.builder=load(ROOT/'tools/source_build/owned_v2/rebuild_k_published_RUN101.py','k_builder')
        self.tmp=tempfile.TemporaryDirectory(prefix='k_Source_');self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name).resolve()
    def snapshot(self,p):
        return {str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest()
                for f in p.rglob('*') if f.is_file()}
    def fixture(self):
        v=self.contract.validate(ROOT)
        names={self.contract.FORWARD,'tools/validate_k_published_source.py',
          'tools/source_build/owned_v2/rebuild_A3_RUN101.py',
          'tools/source_build/owned_v2/original/prepare_final197_shared95_Source_only_r1.py',
          'runtime/api/main.py','runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json',
          'evidence/owned-v2-combined341/RUN-build.original.json',
          'evidence/owned-v2-combined341/Native-build.original.json',
          'tools/root_ops/k_published_recovery/historical/g-r2-unadopted.Source.py'}
        names.update(r['path'] for r in v['refs'].values())
        names.update('runtime/hub/'+n for n in v['run']['files'])
        names.update('tools/source_build/owned_v2/historical/combined341/'+n for n in self.contract.RUNTIME_NAMES)
        names.update(r['target'] for r in v['extra'])
        ci=json.loads(v['bodies']['CI-adapter']);names.update((ci['original_path'],ci['adapter_path']))
        for a in json.loads(v['bodies']['thin-CI-adapters'])['adapters']:
            names.update((a['original_path'],a['adapter_path']))
        names.add('tools/root_ops/owned_governed_thin_bridge/r2/generated/observer_owned_governed_entry.Source.py')
        p=self.work/'fixture'
        for n in names:
            dest=p/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,dest)
        return p
    def test_two_rebuilds_exact118_and_same_bytes(self):
        a,b=self.work/'a',self.work/'b'
        v=self.builder.rebuild(ROOT,a);self.assertEqual(v,self.builder.rebuild(ROOT,b))
        self.assertEqual(self.snapshot(a),self.snapshot(b));self.assertEqual(len(self.snapshot(a)),118)
        self.assertFalse(v['runtime_GO'])
    def test_whole_Source_API_profile_index_or_bridge_drift_rejects(self):
        p=self.fixture()
        for i,n in enumerate(('runtime/hub/research_deterministic_grant.py','runtime/api/main.py',
            'evidence/k-published-recovery/RUN-profile.original.json',
            'evidence/k-published-recovery/RUN-index.original.json',
            'tools/root_ops/owned_governed_thin_bridge/r3/generated/observer_owned_governed_entry.Source.py')):
            f=p/n;raw=f.read_bytes();f.write_bytes(raw+b'\n');out=self.work/('refused'+str(i))
            try:
                with self.assertRaises(ValueError):self.builder.rebuild(p,out)
                self.assertFalse(out.exists())
            finally:f.write_bytes(raw)
    def test_authority_accounting_and_parent_relabelling_rejected(self):
        original=json.loads((ROOT/self.contract.FORWARD).read_bytes())
        for change in (lambda d:d.__setitem__('runtime_GO',True),
            lambda d:d['finite_accounting'].__setitem__('old_reserved_executions',0),
            lambda d:d['finite_accounting'].__setitem__('old_actual_worker_seconds',0),
            lambda d:d['finite_accounting'].__setitem__('cumulative_reserved_executions',5),
            lambda d:d['programs'][0]['parent'].__setitem__('sha256','0'*64)):
            d=json.loads(json.dumps(original));change(d);raw=json.dumps(d).encode();reader=self.contract.checked
            def checked(root,name,expected=None):return raw if name==self.contract.FORWARD else reader(root,name,expected)
            with patch.object(self.contract,'checked',side_effect=checked),patch.object(self.contract,'FORWARD_SHA',hashlib.sha256(raw).hexdigest()):
                with self.assertRaises((ValueError,KeyError)):self.contract.validate(ROOT)
    def test_create_only_and_outside_repo(self):
        p=self.work/'existing';p.mkdir();(p/'retain').write_bytes(b'original')
        with self.assertRaisesRegex(ValueError,'CREATE_ONLY_OUTPUT'):self.builder.rebuild(ROOT,p)
        self.assertEqual((p/'retain').read_bytes(),b'original')
        p=ROOT/'never-create-k-test'
        with self.assertRaisesRegex(ValueError,'OUTPUT_OUTSIDE_REPOSITORY'):self.builder.rebuild(ROOT,p)
        self.assertFalse(p.exists())
if __name__=='__main__':unittest.main()
