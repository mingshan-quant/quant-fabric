"""Native file-hash versus signed-result identity, using the existing shards."""
from pathlib import Path
from copy import deepcopy
import json,sys,unittest
HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE/'tests'),str(HERE),str(HERE/'producer'),str(HERE/'core/producer')]
import test_r41_closed_jobs_v1 as fixture
sys.path.insert(0,str(HERE/'core/producer'))
import closed_jobs_v1 as J
import result_delivery as D
import contract_v1 as C


class NativeAcceptance(unittest.TestCase):
    def setUp(self):
        self.base=fixture.Acceptance('test_receipt_full_result_bytes_and_original_validator_bound')
        self.base.setUp();self.addCleanup(self.base.doCleanups)
        self.root=self.base.root;self.files=self.base.files;self.target=self.base.target
        self.target.update(status='LOCAL_RESULT_READY',stage='LOCAL_DEV_L1',local_plan_id='a'*64,
            research_config_sha256='b'*64,research_pair='BTC/USDT:USDT',attempt_id='c'*64,
            data_sha256={'BTC-1h-futures.json':'d'*64},evaluation_sha256='e'*64)
        self.target.pop('delivery_kind',None)
        result={k:self.target[k]for k in('item','attempt_id','candidate_hash','research_config_sha256','local_plan_id')}
        result.update(pair=self.target['research_pair'],research_status='LOCAL_UNSIGNED_COMPLETE',completed_at='2026-11-02T15:00:00.123456Z',
            input_binding={k:self.target[k]for k in('data_sha256','evaluation_sha256')})
        path=self.root/'items/50/result.json';self.files.atomic(path,result)
        self.target['result_sha256']=J.digest(path.read_bytes())
        transport,doc=J._native_transport_identity(self.root,self.target,C.canonical_bytes)
        self.receipt={'schema_version':1,'receipt_id':'research-result-'+J.digest(C.canonical_bytes(['research-01',transport])),
          'status':'VERIFIED','purpose':'RESEARCH_RESULT_ONLY','result_sha256':transport,
          'candidate_sha256':doc['candidate_sha256'],'original_decision':'TEST','first_received_at':'2026-11-02T15:00:01Z',
          'duplicate':False,'execution_qualification':'NOT_GRANTED','live':False}
        raw=J.encoded(self.receipt);ref='outbox/result_receipts/'+J.digest(raw)+'.json';self.files.exclusive(self.root/ref,raw)
        self.files.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'research-01'})
        self.row=dict(schema_version=1,status='VERIFIED',delivery_kind='RESEARCH_RESULT',producer_id='research-01',
          item='50',param_id=self.target['param_id'],result=doc,result_sha256=transport,
          receipt=self.receipt,receipt_ref=ref,receipt_sha256=J.digest(raw))
        self.path=self.root/('outbox/result-'+transport+'.result-queued');self.files.atomic(self.path,self.row)

    def accepted(self,job=None):
        return J.accepted_light_result(self.root,job or self.target,process_alive=lambda *args:False,
            receipt_validator=D.validate_receipt,canonical_bytes=C.canonical_bytes)

    def test_native_original_file_hash_is_not_transport_hash_and_exact_receipt_closes(self):
        self.assertNotEqual(self.target['result_sha256'],self.row['result_sha256'])
        proof=self.accepted();self.assertIsNotNone(proof)
        self.assertEqual(proof['result_file_sha256'],self.target['result_sha256'])
        self.assertEqual(proof['outbox_ref'],str(self.path.relative_to(self.root)))

    def test_no_receipt_inflight_failed_full_package_or_parent_never_closes(self):
        raw=self.path.read_bytes();self.row['status']='QUEUED';self.files.atomic(self.path,self.row)
        self.assertIsNone(self.accepted());self.path.write_bytes(raw)
        for change in ({'status':'RESEARCHING'},{'status':'FAILED'},{'native_h9_version':'a'*64},
                       {'parent_feedback':{'key':'protected'}}):
            target=dict(self.target,**change);self.assertIsNone(self.accepted(target))

    def test_original_result_or_receipt_corruption_cannot_close(self):
        result=self.root/'items/50/result.json';raw=result.read_bytes();result.write_bytes(b'{}\n')
        with self.assertRaisesRegex(ValueError,'original_result_identity'):self.accepted()
        result.write_bytes(raw);receipt=self.root/self.row['receipt_ref'];receipt.write_bytes(receipt.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'accepted_receipt_identity'):self.accepted()

    def test_same_atomic_format_restores_all_logical_jobs_and_original_file(self):
        p=self.root/'state/continuation.json';state=J.load(self.root,p.read_bytes())
        state['supply']['jobs'].append(deepcopy(self.target))
        J.save(self.root,state,atomic=self.files.atomic,exclusive=self.files.exclusive,eligible=None)
        before=J.load(self.root,p.read_bytes());original=(self.root/'items/50/result.json').read_bytes()
        def eligible(job):return self.accepted(job)if job['item']=='50'else None
        result=J.save(self.root,before,atomic=self.files.atomic,exclusive=self.files.exclusive,eligible=eligible,compact_at=1)
        self.assertEqual(result['archived_jobs'],1)
        restored=J.load(self.root,p.read_bytes());self.assertEqual(restored['supply']['jobs'],before['supply']['jobs'])
        self.assertEqual((self.root/'items/50/result.json').read_bytes(),original)
        self.assertNotIn('50',{j['item']for j in json.loads(p.read_bytes())['supply']['jobs']})

if __name__=='__main__':unittest.main()
