"""Worker wiring tests use mocked stages, not formal diagnostic receipts."""
import tempfile,unittest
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
