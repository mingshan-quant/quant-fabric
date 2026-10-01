import copy,json,unittest
from pathlib import Path
from repair_allocation125 import successor
B=Path(__file__).resolve().parent

class RepairAllocation(unittest.TestCase):
 def setUp(self):
  self.old=json.loads((B/'supply-inputs/policy.json').read_bytes())
  self.worker={'version':'1.1.23.125','source_hash':'a'*64,'package_hash':'b'*64,'manifest_identity_hash':'c'*64}
  self.proof={'no_model_call':True,'status_ok':True,'scope':'research_profile_v1',
   'worker_identity':self.worker,'task_id':'economic-loop-supply-c01-preflight-v125-001',
   'evidence':{'path':'fixture-not-runtime','sha256':'d'*64}}
  self.rounds=[{'sequence':1,'decision':{'status':'EXECUTION_FAILURE'},
   'request':{'task':{'task_id':'old-fixture'}},'request_reference':{'sha256':'e'*64}}]
 def test_no_refund_no_reset_no_scope_change(self):
  before=copy.deepcopy(self.old);n=successor(self.old,self.rounds,self.worker,self.proof)
  self.assertEqual(self.old,before);self.assertEqual(n['budget']['max_proposals'],5)
  self.assertEqual(n['budget']['max_economic_executions'],4)
  self.assertEqual(n['resource_bound']['maximum_reserved_worker_seconds'],8700)
  for k in ('expires_at','not_before','template','risk_limits','research_profile','mission_source','sop_source'):
   self.assertEqual(n[k],self.old[k])
 def test_missing_or_false_repair_proof_fails(self):
  for key,value in [('status_ok',False),('no_model_call',False),('scope','paid-model'),('worker_identity',{})]:
   p=copy.deepcopy(self.proof);p[key]=value
   with self.assertRaises(AssertionError):successor(self.old,self.rounds,self.worker,p)
 def test_nonfailed_or_extra_round_refuses(self):
  for rows in ([],self.rounds*2,[dict(self.rounds[0],decision={'status':'PROGRAM_PUBLISHED'})]):
   with self.assertRaises(AssertionError):successor(self.old,rows,self.worker,self.proof)
 def test_budget_drift_refuses(self):
  old=copy.deepcopy(self.old);old['budget']['max_proposals']=7
  with self.assertRaises(AssertionError):successor(old,self.rounds,self.worker,self.proof)

if __name__=='__main__':unittest.main(verbosity=2)
