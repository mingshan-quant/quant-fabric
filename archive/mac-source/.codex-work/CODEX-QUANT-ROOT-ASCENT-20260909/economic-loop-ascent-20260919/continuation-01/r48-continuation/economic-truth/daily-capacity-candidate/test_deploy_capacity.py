import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

Q=Path(__file__).resolve().parent;C=Q.parents[2]
sys.path[:0]=[str(Q),str(Q/'preimage'),str(C/'operations/candidate/10_scripts')]
import deploy_capacity as deploy


def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


io=module(C.parent/'program_activation.py','io_for_capacity')


class DeployTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.bundle=self.root/'bundle'
        for rel in ('source-cas-plan.json','preimage/reporting_dimensions.py','candidate/reporting_dimensions.py',
            'preimage/delivery-checkpoint.json','candidate/delivery-checkpoint.json',
            'preimage/source-reference.json','candidate/source-reference.json'):
            io.frozen(self.bundle/rel,(Q/rel).read_bytes())
        self.plan=json.loads((Q/'source-cas-plan.json').read_bytes())
        self.base=self.root/'04_reports'/deploy.MISSION
        (self.base/'knowledge/runtime').mkdir(parents=True)
        io.frozen(self.root/'10_scripts/reporting_dimensions.py',(Q/'preimage/reporting_dimensions.py').read_bytes())
        io.frozen(self.base/'knowledge/delivery-checkpoint.json',(Q/'preimage/delivery-checkpoint.json').read_bytes())
        io.frozen(self.base/self.plan['prior_source_path'],(Q/'preimage/source-reference.json').read_bytes())
        spec=json.loads((Q/'candidate/source-reference.json').read_bytes())['frozen_capacity']
        for selector in spec['fields'].values():
            ref=selector['source'];name=Path(ref['path']).name
            body=(C/'r48-continuation/capacity'/name).read_bytes()
            self.assertEqual(io.sha(body),ref['sha256']);io.frozen(self.root/ref['path'],body)

    def tearDown(self):self.tmp.cleanup()

    def behavior(self):
        m=module(self.root/'10_scripts/reporting_dimensions.py','isolated_dimensions')
        values,sources=m.collect_auxiliary(self.root,'2026-09-20T22:45:00Z')
        return values,sources

    def test_apply_replay_then_functional_restore(self):
        before,_=self.behavior();self.assertNotIn('frozen_capacity',before)
        receipt=deploy.apply(self.root,self.bundle,io)
        after,src=self.behavior();self.assertEqual(after['frozen_capacity']['shortfall_bytes'],2158604288)
        self.assertEqual(src['frozen_capacity']['status'],'READ')
        self.assertTrue(deploy.apply(self.root,self.bundle,io)['replay'])
        for target,pre in [(self.base/'knowledge/delivery-checkpoint.json','delivery-checkpoint.json'),
                (self.root/'10_scripts/reporting_dimensions.py','reporting_dimensions.py')]:
            io.replace_checked(target,target.read_bytes(),(self.bundle/'deployment-preimage'/pre).read_bytes())
        restored,_=self.behavior();self.assertEqual(restored,before)
        self.assertTrue((self.base/self.plan['new_source_path']).exists())

    def test_failure_after_each_write_restores_behavior(self):
        for stage in ('code','index'):
            def fault(at):
                if at==stage:raise RuntimeError('INJECTED_'+at)
            with self.assertRaises(RuntimeError):deploy.apply(self.root,self.bundle,io,fault)
            self.assertNotIn('frozen_capacity',self.behavior()[0])
            self.assertEqual((self.base/'knowledge/delivery-checkpoint.json').read_bytes(),(Q/'preimage/delivery-checkpoint.json').read_bytes())

    def test_foreign_CAS_preserved(self):
        p=self.base/'knowledge/delivery-checkpoint.json';p.write_bytes(b'{"foreign":true}')
        with self.assertRaises(AssertionError):deploy.apply(self.root,self.bundle,io)
        self.assertEqual(p.read_bytes(),b'{"foreign":true}')
        self.assertNotIn('frozen_capacity',self.behavior()[0])


if __name__=='__main__':unittest.main(verbosity=2)
