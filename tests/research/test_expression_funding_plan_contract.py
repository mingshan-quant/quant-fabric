"""Synthetic native plan identity tests, never live reservations or receipts."""
import copy,json,time,unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch
from qf.research import research_funding_clock as Funding
from producer import runtime_context_v1 as R
import continuing_plan as C
import input_versions as I
import supply_core as S
from tests.test_r55_node_research_config import configuration
import tests.test_r55_native_fresh_catalogue as NativeFixture

class NativeFundingPlan(unittest.TestCase):
 def test_config_explicit_contract_is_schema2_and_closed(self):
  value=configuration();value.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW',funding_time_contract='EXACT_MS_V1')
  self.assertEqual(C.research_configuration(value),value)
  for change in ({'schema_version':1},{'funding_time_contract':'WRONG'}):
   with self.subTest(change=change),self.assertRaises(ValueError):C.research_configuration(dict(value,**change))
 def test_original_planner_pins_contract_before_capture(self):
  f=NativeFixture.FreshCatalogue('test_fresh_reserves_original_queue_once_and_keeps_old_D24');f.setUp();self.addCleanup(f.doCleanups)
  value=configuration();value.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW',funding_time_contract='EXACT_MS_V1')
  S.atomic(f.root/C.NODE_RESEARCH_PATH,value)
  plan=I.make_native_plan(f.root,f.at);self.assertTrue(plan['ready'])
  self.assertEqual(plan['identity']['funding_time_contract'],'EXACT_MS_V1')
  self.assertEqual(plan['plan_id'],S.digest(plan['identity']))
  again=I.make_native_plan(f.root,f.at);self.assertEqual(plan,again)
  old=copy.deepcopy(plan);del old['identity']['funding_time_contract'];self.assertNotEqual(S.digest(old['identity']),plan['plan_id'])
  with self.assertRaisesRegex(ValueError,'native_funding_time_contract_identity'):I.native_plan(old)
 def test_original_job_fields_preserve_raw_contract_only_when_declared(self):
  plan={'plan_id':'a'*64,'binding':{'input_version':'b'*64,'config_sha256':'c'*64,'evaluation_sha256':'d'*64},'param_id':'NR'+'e'*16,'strategy_sha256':'f'*64,
        'identity':{'version':C.NODE_RESEARCH_VERSION,'timerange':'20260101-20260201','data_sha256':{},'pair':'BTC/USDT:USDT','rule':{'folds':[],'criteria':{}}},
        'research_configuration':{'sha256':'1'*64,'value':{'funding_time_contract':'EXACT_MS_V1'}},'research_question_sha256':'2'*64}
  state={'supply':{'pending_batch':None}}
  _,job=R._local_fields(None,state,plan=plan);self.assertEqual(job['research_funding_contract'],'RAW_MS_FUNDING_EXIT_ENTRY_V1')
  del plan['research_configuration']['value']['funding_time_contract']
  _,old=R._local_fields(None,state,plan=plan);self.assertNotIn('research_funding_contract',old)
 def test_synthetic_original_capture_publish_restart_and_job(self):
  import loop as L
  f=NativeFixture.FreshCatalogue('test_fresh_reserves_original_queue_once_and_keeps_old_D24');f.setUp();self.addCleanup(f.doCleanups)
  value=configuration();value.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW',funding_time_contract='EXACT_MS_V1')
  S.atomic(f.root/C.NODE_RESEARCH_PATH,value);plan=I.make_native_plan(f.root,f.at)
  stage=I.stage_path(f.root,plan);folder=stage/'futures';folder.mkdir(parents=True)
  left,right=[int(I.day(v).timestamp()*1000) for v in plan['download_timerange'].split('-')]
  for name in I.input_names(plan):
   if 'funding_rate' in name:continue
   rows=[[t,100.,101.,99.,100.,1.] for t in range(left,right,3600000)]
   (folder/name).write_bytes(S.canonical(rows)+b'\n')
  def read(url):
   q=parse_qs(urlsplit(url).query);symbol=q['symbol'][0]
   return S.canonical([{'symbol':symbol,'fundingTime':left+10,'rateType':'Regular','fundingRate':'0.0035','markPrice':'100'}])
  funding=I.complete_public_funding(f.root,plan,deadline=time.monotonic()+30,read=read)
  self.assertTrue(all(v['raw_replay_required'] for v in funding.values()))
  receipt={'status':'EXITED','exit_code':0,'resource_stop':None,'engine_version':plan['identity']['native_profile']['engine'],
           'plan_id':plan['plan_id'],'execution_id':plan['execution_id'],'attempt':plan['attempt'],
           'funding_completion':funding,'closed_snapshot':I.freeze_closed_snapshot(f.root,plan)}
  version=I.publish(f.root,plan,receipt);self.assertEqual(I.publish(f.root,plan,receipt),version)
  context=R.local_context(f.root,version);self.assertEqual(context['manifest']['identity']['funding_time_contract'],'EXACT_MS_V1')
  with patch.object(C,'research_followup',return_value=None):
   R.preregister_fresh(f.root,version);job=L._local_reserve(f.root,R)
  self.assertEqual(job['research_funding_contract'],Funding.CONTRACT)
  self.assertEqual(L._local_reserve(f.root,R),job)
  binding=Funding.make_binding(Path(context['config']['datadir']),context['manifest'],[job['research_pair']])
  events=Funding.load_events(binding)[job['research_pair']];self.assertEqual(events[0][0],left+10)
  page=Path(context['config']['datadir'])/binding['pairs'][job['research_pair']]['pages'][0]['path']
  before=page.read_bytes();page.write_bytes(before+b'x')
  with self.assertRaisesRegex(ValueError,'source_changed'):Funding.load_events(binding)
  page.write_bytes(before)
  self.assertEqual(R.native_active_plan(f.root,S.state_locked(f.root))['plan_id'],job['local_plan_id'])
