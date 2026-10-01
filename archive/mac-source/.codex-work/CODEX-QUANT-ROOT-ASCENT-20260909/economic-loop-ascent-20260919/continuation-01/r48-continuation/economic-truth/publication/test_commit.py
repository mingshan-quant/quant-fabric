import copy
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
import commit_knowledge as h
from prepare import HERE,C,R,D,K,io

fresh=json.loads((HERE/'fresh-read.json').read_bytes())
contract=types.ModuleType('qf_knowledge_publication.contract')
exec(compile(fresh['files'][str(R/'10_scripts/qf_knowledge_publication/contract.py')]['text'],'<fresh-contract>','exec'),contract.__dict__)
facts=h.module(C/'operations/candidate/10_scripts/mission_live_facts.py','tested_facts')

class Publisher:
    @staticmethod
    def writer(p):return io.lock(p/'publication-writer.lock')

class TestCommit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.bundle=self.root/'report-bundle';self.bundle.mkdir()
        self.d=self.root/D.relative_to(R);self.k=self.root/K.relative_to(R);self.k.mkdir(parents=True)
        (self.d/'knowledge/runtime').mkdir(parents=True)
        for p in (HERE/'prepared').iterdir():io.frozen(self.bundle/p.name,p.read_bytes())
        self.plan=json.loads((self.bundle/'plan.json').read_bytes())
        # Fixture evidence remains separate from actual sources. Preserve real schemas.
        for ref in self.plan['references'].values():
            data=io.encoded({'fixture':ref['path']});ref['sha256']=io.sha(data);io.frozen(self.root/ref['path'],data)
        old=json.loads((self.bundle/'checkpoint.preimage.json').read_bytes())
        new=json.loads((self.bundle/'checkpoint.json').read_bytes())
        for e in old['entries']:
            data=io.encoded({'fixture':e['role']});io.frozen(self.d/e['path'],data);e['sha256']=io.sha(data)
        new['entries']=[copy.deepcopy(e) for e in old['entries'] if e['role'] not in h.MAPPING]+[e for e in new['entries'] if e['role'] in h.MAPPING]
        for name,obj in [('checkpoint.preimage.json',old),('checkpoint.json',new)]:
            data=io.encoded(obj);(self.bundle/name).write_bytes(data);self.plan['files'][name]=io.sha(data)
        (self.bundle/'plan.json').write_bytes(io.encoded(self.plan))
        for target,name in [(self.k/h.DOC,'source.preimage.md'),(self.k/h.MANIFEST,'manifest.preimage.json'),(self.d/'knowledge/delivery-checkpoint.json','checkpoint.preimage.json')]:io.frozen(target,(self.bundle/name).read_bytes())
    def commit(self,**kw):return h.apply(self.root,self.bundle,io,facts,contract,Publisher,**kw)
    def test_success_history_other_roles_and_dedup(self):
        first=self.commit();second=self.commit()
        self.assertEqual(first['status'],'SOURCE_AND_EXISTING_CHECKPOINT_COMMITTED');self.assertTrue(second['replay'])
        self.assertEqual((self.k/'qf-research-recovery-20260915.r25.md').read_bytes(),(self.bundle/'source.preimage.md').read_bytes())
        self.assertTrue(second['other_roles_preserved'])
    def test_source_cas_refuses_other_writer(self):
        (self.k/h.DOC).write_text('concurrent change')
        with self.assertRaisesRegex(ValueError,'foreign_update'):self.commit()
        self.assertFalse((self.bundle/'intent.json').exists())
    def test_checkpoint_cas_refuses_other_writer(self):
        (self.d/'knowledge/delivery-checkpoint.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'foreign_update'):self.commit()
    def test_frozen_reference_tamper(self):
        (self.root/next(iter(self.plan['references'].values()))['path']).write_text('bad')
        with self.assertRaisesRegex(ValueError,'frozen_reference_mismatch'):self.commit()
    def test_source_interruption_recovers(self):
        def crash(stage):
            if stage=='source':raise RuntimeError('injected')
        with self.assertRaisesRegex(RuntimeError,'injected'):self.commit(fault=crash)
        self.assertEqual(self.commit()['status'],'SOURCE_AND_EXISTING_CHECKPOINT_COMMITTED')
    def test_manifest_interruption_recovers(self):
        def crash(stage):
            if stage=='manifest':raise RuntimeError('injected')
        with self.assertRaisesRegex(RuntimeError,'injected'):self.commit(fault=crash)
        self.assertEqual(self.commit()['status'],'SOURCE_AND_EXISTING_CHECKPOINT_COMMITTED')
    def test_existing_lock_busy(self):
        with Publisher.writer(self.k):
            with self.assertRaises(BlockingIOError):self.commit()
    def test_claim_safety(self):
        text=(self.bundle/h.DOC).read_text()
        for phrase in ['POTENTIAL REPLICATION','20% 目标未达到','DEVELOPMENT_EXPOSED','c2 原始','9000','2,158,604,288']:
            self.assertIn(phrase,text)
        self.assertEqual(contract.validate_document(text.encode())['revision'],26)

if __name__=='__main__':unittest.main()
