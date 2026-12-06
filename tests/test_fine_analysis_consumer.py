"""Worker wiring tests use mocked stages, not formal diagnostic receipts."""
import tempfile,unittest
import os,sys
from pathlib import Path
from unittest.mock import patch
from producer import node_runtime_v1 as N

class FineConsumer(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();(self.root/'state').mkdir();self.item=self.root/'items'/'12';self.item.mkdir(parents=True);self.src=self.root/'source.py';self.src.write_text('class Demo: pass\n')
  self.job={'item':'12','attempt_id':'a'*64,'candidate_hash':'b'*64,'analysis_plan_id':'c'*64,'analysis_request_id':'d'*64,'param_id':'NRfoo','timerange':'20260115-20260228'}
  self.execution={'context':{},'plan':{'identity':{'profile':'FIXED_EXPRESSION_B'}},'source':self.src,'loaded':{'fixture':True},'public_cache':{'fixture':True}}
  for obj,name,kw in [(N,'_fine_analysis_context',{'return_value':self.execution}),(N,'local_backtest_config',{'return_value':{}})]:
   p=patch.object(obj,name,**kw);p.start();self.addCleanup(p.stop)
  from analysis_gate_v1 import configured_analysis_config
  p=patch('analysis_gate_v1.configured_analysis_config',return_value=({},{}));p.start();self.addCleanup(p.stop)
 def row(self,tag,code=0):return {'tag':tag,'core_result':{'exit_code':code,'timed_out':False,'resource_stop':None}}
 def test_two_stages_recorded_and_replay_refused(self):
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag)) as stage:
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0);self.assertEqual([c.args[4] for c in stage.call_args_list],['lookahead','recursive'])
   with self.assertRaisesRegex(ValueError,'fine_analysis_existing_work_requires_inspection'):N._inside_fine_analysis(self.root,self.job,object())
  import json
  result=json.loads((self.item/'result.json').read_bytes());self.assertEqual(result['qualification'],'NOT_GRANTED');self.assertEqual(result['execution_status'],'COMPLETE')
 def test_analysis_config_uses_double_cost(self):
  with patch.object(N,'local_backtest_config',return_value={}) as config,patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag)):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0)
   config.assert_called_once_with(self.execution['context'],cost2x=True)
 def test_generic_adapted_scope_is_not_reported_as_original(self):
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION'
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag)),patch.object(N,'_validate_native_h9_stage'):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0)
   record=N.validate_fine_analysis_result(self.root,self.job,object())
   self.assertEqual(record['diagnostic_scope'],'GENERIC_ADAPTED_FULL_POOL')
 def test_generic_recursive_log_pass_is_not_decision_coverage(self):
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION'
  with patch('analysis_gate_v1.native_h9_analysis_conclusion',return_value='PASS'):
   self.assertEqual(N._expression_stage_conclusion(self.root,self.job,self.execution,'recursive',{}),'UNKNOWN')
   self.assertEqual(N._expression_stage_conclusion(self.root,self.job,self.execution,'lookahead',{}),'PASS')
 def test_first_failed_stops_second(self):
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag,1)) as stage:
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),1);self.assertEqual(stage.call_count,1)
  import json
  result=json.loads((self.item/'result.json').read_bytes());self.assertEqual(result['execution_status'],'FAILED');self.assertEqual(result['failed_stage'],'lookahead')
 def test_result_rejects_changed_double_cost_config(self):
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag)):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0)
  with patch.object(N,'_validate_native_h9_stage'):
   result=N.validate_fine_analysis_result(self.root,self.job,object());self.assertEqual(result['qualification'],'NOT_GRANTED')
   (self.item/'execution/config_analysis.json').write_text('{"fee":0}')
   with self.assertRaisesRegex(ValueError,'fine_analysis_double_cost_config_changed'):N.validate_fine_analysis_result(self.root,self.job,object())
 def test_f8_bounded_decisions_are_distinct_and_revalidated(self):
  import json
  from producer import expression_f8_recursive_proof_v1 as Proof
  self.execution['plan']['identity']['profile']='FIXED_EXPRESSION_F8'
  self.execution['context']['expression_originals']={'packet':b'fixture'}
  coverage={'state':'COVERAGE_ONLY_NOT_A_RECEIPT','samples':1,'qualification':'NOT_GRANTED'}
  rows=[self.row('f8_recursive_123')]
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag)),patch.object(N,'_run_f8_recursive_stages',return_value={'stages':rows,'coverage':coverage}),patch.object(Proof,'_pairs_and_clocks',return_value=(['fixture'],[123])),patch.object(N,'_validate_native_h9_stage'),patch.object(N,'_f8_recursive_evidence',return_value=coverage):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0)
   record=N.validate_fine_analysis_result(self.root,self.job,object())
   self.assertEqual(record['bounded_recursive']['status'],'PASS');self.assertEqual(record['qualification'],'NOT_GRANTED')
   path=self.item/'result.json';record['decision_coverage']['stages'][0]['tag']='f8_recursive_456';path.write_text(json.dumps(record))
   with self.assertRaisesRegex(ValueError,'fine_analysis_coverage_order'):N.validate_fine_analysis_result(self.root,self.job,object())
 def test_failed_recursive_does_not_run_seven_stages(self):
  self.execution['plan']['identity']['profile']='FIXED_EXPRESSION_F8'
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag,1 if tag=='recursive' else 0)),patch.object(N,'_run_f8_recursive_stages') as seven,patch.object(N,'_validate_native_h9_stage'):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),1);seven.assert_not_called()
   self.assertEqual(N.validate_fine_analysis_result(self.root,self.job,object())['bounded_recursive']['status'],'UNKNOWN')
 def test_original_engine_identity_and_interpreter_are_required(self):
  from types import SimpleNamespace
  native={'identity':{'engine':'2026.11','engine_manifest_digest':'original'}}
  runtime=SimpleNamespace(engine_metadata=lambda:{'freqtrade':'2026.11'},configured_engine=lambda:(None,{'version':'2026.11','manifest_digest':'original'}))
  with patch.dict(os.environ,{'QF_THIN_PYTHON':sys.executable}):
   self.assertEqual(N._fine_analysis_engine(native,runtime)['freqtrade'],'2026.11')
   native['identity']['engine_manifest_digest']='other'
   with self.assertRaisesRegex(ValueError,'local_result_engine_binding'):N._fine_analysis_engine(native,runtime)
  with patch.dict(os.environ,{'QF_THIN_PYTHON':'/different/python'}):
   with self.assertRaisesRegex(ValueError,'local_runner_explicit_unsigned_job'):N._fine_analysis_engine(native,runtime)
