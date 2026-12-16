"""Worker wiring tests use mocked stages, not formal diagnostic receipts."""
import tempfile,unittest
import os,sys
from pathlib import Path
from unittest.mock import patch
from qf.runtime.mini import node_runtime_v1 as N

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
 def test_v4_missing_marker_is_unknown_and_not_replayed(self):
  import hashlib
  self.job.update(analysis_plan_schema='qf.fine-analysis-plan.v4-research',strategy_sha256='f'*64)
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION'
  self.execution['analysis_proposal']={'identity':{'packet_sha256':'e'*64,'startup_proposal':{'strategy_startup':168}}}
  def stage(root,job,ex,core,tag,interval,**kw):
   path=self.item/(tag+'.stdout.txt');path.write_text('missing marker\n')
   return dict(self.row(tag),stdout_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
  with patch.object(N,'_original_api_stage',side_effect=stage) as run,patch.object(N,'_generic_decision_clocks',return_value=({'coarse_original_receipt':'d'*64},[1])):
   with self.assertRaisesRegex(ValueError,'generic_v4_startup_missing'):N._inside_fine_analysis(self.root,self.job,object())
   self.assertFalse((self.item/'result.json').exists());self.assertEqual(run.call_count,1)
   with self.assertRaisesRegex(ValueError,'fine_analysis_existing_work_requires_inspection'):N._inside_fine_analysis(self.root,self.job,object())
   self.assertEqual(run.call_count,1)
 def test_v4_both_stages_consume_bound_marker_in_synthetic_fixture(self):
  import hashlib,json
  self.job.update(analysis_plan_schema='qf.fine-analysis-plan.v4-research',strategy_sha256='f'*64)
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION'
  self.execution['analysis_proposal']={'identity':{'packet_sha256':'e'*64,'startup_proposal':{'strategy_startup':168}}}
  expected={'schema':'qf.expression-startup-binding-research.v1','scope':'ISOLATED_UNAUTHENTICATED','qualification':'NOT_GRANTED',
     'source_sha256':'f'*64,'packet_sha256':'e'*64,'receipt_sha256':'d'*64,'startup_hours':168,
     'attempt_id':self.job['attempt_id'],'candidate_hash':self.job['candidate_hash']}
  def stage(root,job,ex,core,tag,interval,**kw):
   path=self.item/(tag+'.stdout.txt');path.write_text('QF_V4_STARTUP_BINDING_V1 '+json.dumps(expected)+'\n')
   return dict(self.row(tag),stdout_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
  coverage={'status':'PASS','qualification':'NOT_GRANTED'}
  with patch.object(N,'_original_api_stage',side_effect=stage) as run,patch.object(N,'_generic_decision_clocks',return_value=({'coarse_original_receipt':'d'*64},[1])),patch.object(N,'_run_generic_recursive_stages',return_value={'stages':[],'coverage':coverage}):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0);self.assertEqual(run.call_count,2)
  record=json.loads((self.item/'result.json').read_bytes());self.assertEqual(record['qualification'],'NOT_GRANTED');self.assertEqual(record['bounded_recursive'],coverage)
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
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag,1)),patch.object(N,'_validate_native_h9_stage'):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),1)
   record=N.validate_fine_analysis_result(self.root,self.job,object())
   self.assertEqual(record['diagnostic_scope'],'GENERIC_ADAPTED_FULL_POOL')
 def test_v4_startups_are_separate_from_legacy_and_bind_expression(self):
  from producer import expression_preheat_research_v1 as P
  packet={'expression':'synthetic'}
  with patch.object(P,'required',return_value={'lookback_hours':168}):
   proposal={'schema':'qf.fine-analysis-plan.v4-research',
      'startup_proposal':P.recursive_startups_research({'expression':'synthetic'},strategy_startup=168),
      'actual_loaded_startup':'REQUIRED_AT_RUNTIME'}
   self.assertEqual(N._generic_recursive_startups(packet),(25,30,40,168))
   self.assertEqual(N._generic_recursive_startups(packet,proposal),(168,173,183,193))
   proposal['startup_proposal']['requested']=(25,30,40)
   with self.assertRaisesRegex(ValueError,'generic_v4_startup_changed'):N._generic_recursive_startups(packet,proposal)
 def test_v4_loader_record_is_bound_to_attempt_and_originals(self):
  import json,hashlib
  self.job.update(strategy_sha256='f'*64)
  proposal={'identity':{'packet_sha256':'e'*64,'startup_proposal':{'strategy_startup':168}}}
  expected={'schema':'qf.expression-startup-binding-research.v1','scope':'ISOLATED_UNAUTHENTICATED',
      'qualification':'NOT_GRANTED','source_sha256':'f'*64,'packet_sha256':'e'*64,'receipt_sha256':'d'*64,
      'startup_hours':168,'attempt_id':self.job['attempt_id'],'candidate_hash':self.job['candidate_hash']}
  path=self.item/'lookahead.stdout.txt';row={'tag':'lookahead'}
  def store(text):
   path.write_text(text);row['stdout_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
  with patch.object(N,'_generic_decision_clocks',return_value=({'coarse_original_receipt':'d'*64},[1])):
   store('QF_V4_STARTUP_BINDING_V1 '+json.dumps(expected)+'\n')
   self.assertEqual(N._v4_startup_evidence(self.root,self.job,{'analysis_proposal':proposal},row)['count'],1)
   altered=dict(expected,attempt_id='0'*64);store('QF_V4_STARTUP_BINDING_V1 '+json.dumps(altered)+'\n')
   with self.assertRaisesRegex(ValueError,'generic_v4_startup_binding_changed'):N._v4_startup_evidence(self.root,self.job,{'analysis_proposal':proposal},row)
   store('no loader marker\n')
   with self.assertRaisesRegex(ValueError,'generic_v4_startup_missing'):N._v4_startup_evidence(self.root,self.job,{'analysis_proposal':proposal},row)
 def test_generic_recursive_log_pass_is_not_decision_coverage(self):
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION'
  with patch('analysis_gate_v1.native_h9_analysis_conclusion',return_value='PASS'):
   self.assertEqual(N._expression_stage_conclusion(self.root,self.job,self.execution,'recursive',{}),'UNKNOWN')
   self.assertEqual(N._expression_stage_conclusion(self.root,self.job,self.execution,'lookahead',{}),'PASS')
 def test_forward_terminal_replaces_only_the_execution_view(self):
  import hashlib,json
  import supply_core as S
  clock=1772060400000
  pool=['COIN%02dUSDT'%i for i in range(30)]
  terminal={'decision_candle_open_ms':clock,'executable_open_ms':clock+3600000,'long':[],'short':[]}
  first={'decision_candle_open_ms':clock-86400000,'long':pool[:6],'short':pool[6:12]}
  packet={'coarse_original_receipt':'e'*64,'pool':pool,'rebalance_points':[first,terminal]}
  raw=json.dumps(packet).encode()
  pin=hashlib.sha256(raw).hexdigest()
  target={'schema':'qf.expression-forward-terminal-target-research.v1','packet_sha256':pin,
          'receipt_sha256':'e'*64,**dict(terminal,long=pool[:6],short=pool[6:12])}
  target['identity_sha256']=S.digest(target)
  path=self.root/'freeze'/'coarse-books'/pin/'PACKET.json'
  path.parent.mkdir(parents=True)
  path.write_bytes(raw)
  self.execution['context']['research_configuration']={'research_expression_generic':{'packet_sha256':pin}}
  self.assertEqual(N._generic_decision_clocks(self.root,self.execution),(packet,[first['decision_candle_open_ms']]))
  self.execution['analysis_proposal']={'identity':{'schema':N.FORWARD_ANALYSIS_SCHEMA,
     'packet_sha256':pin,'finite_last_execution_ms':clock+3600000,
     'terminal_target_sha256':target['identity_sha256']}, 'terminal_target':target}
  view,clocks=N._generic_decision_clocks(self.root,self.execution)
  self.assertEqual(clocks,[first['decision_candle_open_ms'],clock])
  self.assertEqual(view['rebalance_points'],[first,dict(terminal,long=pool[:6],short=pool[6:12])])
  self.assertEqual(path.read_bytes(),raw)
  target['long']=pool[12:18]
  with self.assertRaisesRegex(ValueError,'generic_forward_terminal_target_changed'):
   N._generic_decision_clocks(self.root,self.execution)

 def test_forward_attestation_cannot_replay_a_v4_marker_or_another_attempt(self):
  import hashlib,json
  schema='qf.fine-analysis-plan.v5-forward-research'
  self.job.update(analysis_plan_schema=schema,strategy_sha256='f'*64,analysis_strategy_class='QFForward'+'a'*16)
  identity={'schema':schema,'packet_sha256':'e'*64,'startup_proposal':{'strategy_startup':96},
            'strategy_class':self.job['analysis_strategy_class'],'finite_source_sha256':'1'*64,
            'finite_last_execution_ms':1772064000000,'terminal_target_sha256':'2'*64}
  proposal={'identity':identity}
  expected={'schema':'qf.expression-forward-startup-binding-research.v1','scope':'ISOLATED_UNAUTHENTICATED',
      'qualification':'NOT_GRANTED','source_sha256':self.job['strategy_sha256'],'packet_sha256':identity['packet_sha256'],
      'receipt_sha256':'3'*64,'startup_hours':96,'attempt_id':self.job['attempt_id'],
      'candidate_hash':self.job['candidate_hash'],'analysis_plan_id':self.job['analysis_plan_id']}
  expected.update({key:identity[key] for key in ('strategy_class','finite_source_sha256',
                                                  'finite_last_execution_ms','terminal_target_sha256')})
  path=self.item/'lookahead.stdout.txt'
  def check(prefix,evidence):
   path.write_text(prefix+' '+json.dumps(evidence)+'\n')
   row={'tag':'lookahead','stdout_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
   return N._v4_startup_evidence(self.root,self.job,{'analysis_proposal':proposal},row)
  marker='QF_FORWARD_STARTUP_BINDING_V1'
  with patch.object(N,'_generic_decision_clocks',return_value=({'coarse_original_receipt':'3'*64},[1])):
   self.assertEqual(check(marker,expected)['count'],1)
   with self.assertRaisesRegex(ValueError,'generic_v4_startup_missing'):
    check('QF_V4_STARTUP_BINDING_V1',expected)
   for key in ('attempt_id','terminal_target_sha256','analysis_plan_id','finite_source_sha256'):
    with self.subTest(key=key),self.assertRaisesRegex(ValueError,'generic_v4_startup_binding_changed'):
     check(marker,dict(expected,**{key:'9'*64}))
  self.assertEqual(N._analysis_strategy(self.job),('QFForward'+'a'*16,'qfforward'+'a'*16+'.py'))

 def test_forward_unknown_lookahead_stops_before_recursive_stages(self):
  import json
  import supply_core as S
  self.job.update(analysis_plan_schema='qf.fine-analysis-plan.v5-forward-research',
                  analysis_strategy_class='QFForward'+'b'*16)
  terminal={'clock':1772060400000}
  terminal['identity_sha256']=S.digest(terminal)
  identity={'schema':self.job['analysis_plan_schema'],'terminal_target_sha256':terminal['identity_sha256']}
  self.job['analysis_plan_id']=S.digest(json.dumps(identity,sort_keys=True,allow_nan=False).encode())
  self.execution['analysis_proposal']={'finite_strategy_source':'class Finite: pass\n',
      'identity':identity,'terminal_target':terminal,'plan_id':self.job['analysis_plan_id']}
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION'
  with (patch.object(N,'_original_api_stage',return_value=dict(self.row('lookahead'),analysis_status='UNKNOWN')) as stage,
        patch.object(N,'_v4_startup_evidence'),patch.object(N,'_validate_native_h9_stage')):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),1)
   stage.assert_called_once()
   result=N.validate_fine_analysis_result(self.root,self.job,object())
   (self.item/'execution'/'forward-terminal.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'fine_analysis_forward_plan_original_changed'):
    N.validate_fine_analysis_result(self.root,self.job,object())
  self.assertEqual(result['failed_stage'],'lookahead')
  self.assertEqual(result['diagnostic_scope'],'FORWARD_ADAPTED_FULL_POOL')
  self.assertEqual(result['qualification'],'NOT_GRANTED')

 def test_generic_recursive_requires_nonempty_exact_decision_samples(self):
  import copy
  clock=1795824000000;packet={'pool':['COIN%02dUSDT'%i for i in range(30)]};rows=[]
  packet['rebalance_points']=[{'decision_candle_open_ms':clock,'long':[],'short':list(packet['pool'])}]
  for symbol in packet['pool']:
   for start in (25,30,40):
    value={'clock_ms':clock,'score':.25,'eligible':30,'rebalance':True,'long':False,'short':True}
    rows.append({'pair':symbol[:-4]+'/USDT:USDT','startup':start,'base_rows':49,'part_rows':start,
                 'base':value.copy(),'part':value.copy(),'official_diff':{}})
  trace={'packet_sha256':'a'*64,'clock_ms':clock,'samples':rows}
  self.assertEqual(N._generic_validate_trace(trace,packet,clock,'a'*64),90)
  for change in ('missing','empty','changed','future','duplicate','nonfinite','type','signed_zero'):
   bad=copy.deepcopy(trace)
   if change=='missing':bad['samples'].pop()
   if change=='empty':bad['samples'][0]['part_rows']=0
   if change=='changed':bad['samples'][0]['part']['score']=.5
   if change=='future':bad['samples'][0]['base']['clock_ms']+=3600000;bad['samples'][0]['part']['clock_ms']+=3600000
   if change=='duplicate':bad['samples'][1]=copy.deepcopy(bad['samples'][0])
   if change=='nonfinite':bad['samples'][0]['base']['score']=float('nan');bad['samples'][0]['part']['score']=float('nan')
   if change=='type':bad['samples'][0]['part']['rebalance']=1
   if change=='signed_zero':bad['samples'][0]['base']['score']=0.0;bad['samples'][0]['part']['score']=-0.0
   with self.subTest(change=change),self.assertRaises(ValueError):N._generic_validate_trace(bad,packet,clock,'a'*64)
 def test_generic_strategy_startup_is_not_dropped_or_self_declared(self):
  import copy,sys
  sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'));self.addCleanup(sys.path.pop,0)
  clock=1795910400000;packet={'expression':'ts_rank(ret_1h,6)','pool':['COIN%02dUSDT'%i for i in range(30)]}
  packet['rebalance_points']=[{'decision_candle_open_ms':clock,'long':[],'short':list(packet['pool'])}]
  expected=N._generic_recursive_startups(packet);self.assertEqual(expected,(24,25,30,40));rows=[]
  for symbol in packet['pool']:
   for startup in expected:
    v={'clock_ms':clock,'score':.25,'eligible':30,'rebalance':True,'long':False,'short':True}
    rows.append({'pair':symbol[:-4]+'/USDT:USDT','startup':startup,'base_rows':49,'part_rows':startup,'base':v.copy(),'part':v.copy()})
  trace={'packet_sha256':'a'*64,'clock_ms':clock,'samples':rows}
  self.assertEqual(N._generic_validate_trace(trace,packet,clock,'a'*64,expected_startups=expected),120)
  for mode in ('missing_24','extra_99','duplicate','changed_24'):
   bad=copy.deepcopy(trace)
   if mode=='missing_24':bad['samples']=[s for s in bad['samples'] if s['startup']!=24]
   if mode=='extra_99':bad['samples'][0]['startup']=99
   if mode=='duplicate':bad['samples'][1]=copy.deepcopy(bad['samples'][0])
   if mode=='changed_24':bad['samples'][0]['part']['score']=.5
   with self.subTest(mode=mode),self.assertRaises(ValueError):N._generic_validate_trace(bad,packet,clock,'a'*64,expected_startups=expected)
  packet['expression']='rank_mul(neg(sign(ret_1h)),ts_rank(ret_1h,24))'
  self.assertEqual(N._generic_recursive_startups(packet),(25,30,40))
 def test_generic_exact_original_request_window(self):
  packet={'data_end_ms':1796511600000,'rebalance_points':[{'decision_candle_open_ms':1795910400000,'executable_open_ms':1795914000000}]}
  job={'timerange':'20261129-20261206','analysis_execution_timerange':'1795910400-1796511600'}
  self.assertEqual(N._generic_exact_window(job,packet,'qf.expression-research-source.v2'),job['analysis_execution_timerange'])
  for bad in ('1795906800-1796511600','1795910400-1796515200','1795910400-1796511601','1796511600-1795910400'):
   with self.assertRaises(ValueError):N._generic_exact_window(dict(job,analysis_execution_timerange=bad),packet,'qf.expression-research-source.v2')
  packet={'data_end_ms':1772236800000,'rebalance_points':[{'decision_candle_open_ms':1768431600000,'executable_open_ms':1768435200000}]}
  job={'timerange':'20260115-20260228','analysis_execution_timerange':'1768431600-1772236800'}
  self.assertEqual(N._generic_exact_window(job,packet,'qf.expression-research-source.v3'),job['analysis_execution_timerange'])
  with self.assertRaises(ValueError):N._generic_exact_window(dict(job,analysis_execution_timerange='1768435200-1772236800'),packet,'qf.expression-research-source.v3')
  packet['rebalance_points'][0]['executable_open_ms']+=3600000
  with self.assertRaises(ValueError):N._generic_exact_window(job,packet,'qf.expression-research-source.v3')
 def test_generic_coverage_result_is_separate_and_revalidated(self):
  self.execution['plan']['identity']['profile']='ORIGINAL_GENERIC_EXPRESSION';clock=1795824000000
  proof={'status':'PASS','scope':'ORIGINAL_DECISIONS_FULL_POOL_25_30_40','decision_count':1,
         'pair_count':30,'samples':90,'qualification':'NOT_GRANTED'}
  with patch.object(N,'_original_api_stage',side_effect=lambda root,job,ex,core,tag,interval,**kw:self.row(tag)),\
       patch.object(N,'_generic_decision_clocks',return_value=({},[clock])),\
       patch.object(N,'_generic_recursive_evidence',return_value=proof),patch.object(N,'_validate_native_h9_stage'):
   self.assertEqual(N._inside_fine_analysis(self.root,self.job,object()),0)
   record=N.validate_fine_analysis_result(self.root,self.job,object())
   self.assertEqual(record['bounded_recursive'],proof);self.assertEqual(record['qualification'],'NOT_GRANTED')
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
