"""Synthetic receipts test same-attempt coverage; never real-world authority."""
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import supply_core as S
from producer import node_runtime_v1 as N, expression_f8_recursive_proof_v1 as P, expression_f8_recursive_child_v1 as Child

class Receipts(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();self.item=self.root/'items'/'1';self.item.mkdir(parents=True)
  pool=['S%02dUSDT'%n for n in range(30)];self.clocks=[3600000*n for n in range(1,8)]
  self.packet=json.dumps({'pool':pool,'rebalance_points':[{'decision_candle_open_ms':n} for n in self.clocks]}).encode()
  pin=patch.object(P,'PACKET_SHA256',hashlib.sha256(self.packet).hexdigest());pin.start();self.addCleanup(pin.stop)
  self.job={'item':'1','attempt_id':'a'*64,'candidate_hash':'b'*64,'timerange':'20260115-20260228'};self.execution={'plan':{'identity':{'profile':'FIXED_EXPRESSION_F8'}},'context':{'expression_originals':{'packet':self.packet}}}
  self.specs={}
  for clock in self.clocks:
   tag='f8_recursive_'+str(clock);inv={'argv':['synthetic'],'input_binding':{'stage_tag':tag,'attempt_id':self.job['attempt_id'],'candidate_hash':self.job['candidate_hash']},'python':'synthetic'};spec={'tag':tag,'core_invocation':inv};self.specs[tag]=spec;digest=S.digest(inv)
   value={'clock_ms':clock,'score':-1.,'eligible':30,'rebalance':True,'long':False,'short':True}
   samples=[{'pair':symbol[:-4]+'/USDT:USDT','startup':n,'base_rows':312,'part_rows':n,'base':dict(value),'part':dict(value),'official_diff':{}} for symbol in pool for n in P.STARTUPS]
   trace={'schema':P.SCHEMA,'source_sha256':P.F8_SHA256,'clock_ms':clock,'samples':samples}
   stdout=self.item/(tag+'.stdout.txt');stderr=self.item/(tag+'.stderr.txt');stdout.write_text(Child.MARKER+json.dumps(trace)+'\n');stderr.write_text('')
   result={'exit_code':0,'timed_out':False,'resource_stop':None,'attempt_id':self.job['attempt_id'],'invocation_binding':digest,'stdout_path':str(stdout),'stderr_path':str(stderr),'stdout_sha256':S.file_hash(stdout),'stderr_sha256':S.file_hash(stderr)}
   checkpoint=self.item/(tag+'.execution.json');receipt={'status':'EXITED','binding':digest,'invocation':inv,'pid':123,'born':123.,'result':result}
   running={'checkpoint_path':str(checkpoint),'attempt_id':self.job['attempt_id'],'receipt':{'status':'RUNNING','binding':digest,'pid':123,'born':123.}}
   for name,obj in (('.local_intent.json',spec),('.local_running.json',running),('.execution.json',receipt)):(self.item/(tag+name)).write_bytes(S.canonical(obj)+b'\n')
  stage=patch.object(N,'_stage_spec',side_effect=lambda root,job,execution,tag,interval:self.specs[tag]);stage.start();self.addCleanup(stage.stop)
 def test_complete_stays_coverage_not_grant(self):
  result=N._f8_recursive_evidence(self.root,self.job,self.execution);self.assertEqual(result['samples'],1050);self.assertEqual(result['qualification'],'NOT_GRANTED')
 def test_missing_log_tamper_and_cross_attempt_refused(self):
  tag='f8_recursive_'+str(self.clocks[0]);path=self.item/(tag+'.stdout.txt');old=path.read_bytes();path.write_bytes(old+b'X')
  with self.assertRaises(ValueError):N._f8_recursive_evidence(self.root,self.job,self.execution)
  path.write_bytes(old);running=self.item/(tag+'.local_running.json');v=json.loads(running.read_bytes());v['attempt_id']='f'*64;running.write_bytes(S.canonical(v)+b'\n')
  with self.assertRaises(ValueError):N._f8_recursive_evidence(self.root,self.job,self.execution)
 def test_consistent_log_and_receipt_rewrite_is_not_provenance(self):
  tag='f8_recursive_'+str(self.clocks[0]);path=self.item/(tag+'.stdout.txt');trace=json.loads(path.read_text()[len(Child.MARKER):]);trace['samples'][0]['base']['score']=42.;trace['samples'][0]['part']['score']=42.;path.write_text(Child.MARKER+json.dumps(trace)+'\n')
  receipt_path=self.item/(tag+'.execution.json');receipt=json.loads(receipt_path.read_bytes());receipt['result']['stdout_sha256']=S.file_hash(path);receipt_path.write_bytes(S.canonical(receipt)+b'\n')
  result=N._f8_recursive_evidence(self.root,self.job,self.execution);self.assertEqual(result['qualification'],'NOT_GRANTED')
 def test_existing_running_stage_never_replays(self):
  tag='f8_recursive_'+str(self.clocks[0]);(self.item/'stages'/tag).mkdir(parents=True)
  with self.assertRaises(FileExistsError):N._original_api_stage(self.root,self.job,self.execution,object(),tag,'1h')
