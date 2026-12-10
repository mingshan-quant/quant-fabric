"""Isolated worker wiring; mock stage results are not execution receipts."""
import unittest
from unittest.mock import patch
from producer import node_runtime_v1 as N, expression_f8_recursive_proof_v1 as P

class F8Worker(unittest.TestCase):
 def setUp(self):
  self.job={'item':'synthetic','attempt_id':'a'*64,'timerange':'20260115-20260228'}
  self.execution={'plan':{'identity':{'profile':'FIXED_EXPRESSION_F8'}},'context':{'expression_originals':{'packet':b'fixture'}}}
  self.clocks=list(range(1000000000001,1000000000008))
 def invoke(self,rows,diagnostics=None):
  with patch.object(P,'_pairs_and_clocks',return_value=([],self.clocks)),patch.object(N,'_original_api_stage',side_effect=rows) as stage,patch.object(N,'_f8_recursive_evidence',return_value={'qualification':'NOT_GRANTED'}) as evidence:
   result=N._run_f8_recursive_stages('/synthetic',self.job,self.execution,object(),diagnostics if diagnostics is not None else [{'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None}}]*2)
   return result,stage.call_args_list,evidence.call_count
 def test_same_attempt_and_clock_order(self):
  row={'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None}}
  result,calls,n=self.invoke([row]*7)
  self.assertEqual([c.args[4] for c in calls],['f8_recursive_'+str(v) for v in self.clocks]);self.assertTrue(all(c.args[1] is self.job for c in calls))
  self.assertEqual(n,1);self.assertEqual(result['coverage']['qualification'],'NOT_GRANTED')
 def test_failure_stops_and_keeps_unknown(self):
  good={'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None}};bad={'core_result':{'exit_code':9,'timed_out':False,'resource_stop':None}}
  result,calls,n=self.invoke([good,bad]);self.assertEqual(len(calls),2);self.assertEqual(n,0);self.assertEqual(result['coverage']['qualification'],'NOT_GRANTED');self.assertEqual(result['coverage']['status'],'UNKNOWN')
 def test_non_f8_does_not_launch(self):
  self.execution['plan']['identity']['profile']='FIXED_EXPRESSION_B'
  result,calls,n=self.invoke([]);self.assertIsNone(result);self.assertEqual(calls,[]);self.assertEqual(n,0)
 def test_prior_diagnostic_failure_stops_before_first_stage(self):
  good={'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None}};bad={'core_result':{'exit_code':1,'timed_out':False,'resource_stop':None}}
  result,calls,n=self.invoke([],[good,bad]);self.assertEqual(calls,[]);self.assertEqual(n,0);self.assertEqual(result['coverage']['reason'],'DIAGNOSTIC_FAILED')
 def test_process_outcome_not_diagnostic_qualification(self):
  for result in ({'exit_code':1,'timed_out':False,'resource_stop':None},{'exit_code':0,'timed_out':True,'resource_stop':None},{'exit_code':0,'timed_out':False,'resource_stop':'OOM'}):
   self.assertTrue(N._f8_process_failed({'core_result':result,'analysis_status':'UNKNOWN'}))
  self.assertFalse(N._f8_process_failed({'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None},'analysis_status':'UNKNOWN'}))
