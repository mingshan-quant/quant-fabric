"""Fixed B schema/queue boundaries in synthetic fixtures; no real reservation."""
import copy,unittest
from unittest.mock import patch
import continuing_plan as C
from qf.research import runtime_context_v1 as R
from tests.test_r55_node_research_config import configuration
import tests.test_r55_native_fresh_catalogue as Fixture
import input_versions as I
import supply_core as S

PAIRS=[s+'/USDT:USDT' for s in ('1000PEPE','AAVE','ADA','ALGO','APT','ARB','ATOM','AVAX','BCH','BNB','BTC','DOGE','DOT','ETC','ETH','FIL','INJ','JUP','LINK','LTC','NEAR','OP','SAND','SOL','SUI','TRX','UNI','WIF','XLM','XRP')]
INDEX='c7382e799dda09488f8c98b857487496fc6ccb17879fde679138ac1ddd0f5406'
def bconfig():
 v=configuration();v.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW',training_interval='20260115-20260228',minimum_training_days=6,preheat_hours=312,fee_per_side=.0035,pairs=PAIRS,coordinates=[],funding_time_contract='EXACT_MS_V1',funding_archive_index_sha256=INDEX,research_expression_b=True)
 return v
class FixedBInput(unittest.TestCase):
 def test_explicit_fixed_b_schema_and_wrong_contracts(self):
  v=bconfig();self.assertEqual(C.research_configuration(v),v)
  for changed in ({'research_expression_b':False},{'fee_per_side':.007},{'preheat_hours':288},{'pairs':PAIRS[:-1]}, {'training_interval':'20260116-20260228'},{'funding_archive_index_sha256':'f'*64},{'coordinates':[['trend','P1',1,2,'0','-0.1']]}):
   with self.subTest(changed=changed),self.assertRaises(ValueError):C.research_configuration(dict(v,**changed))
 def test_catalogue_contains_only_b_and_writer_guard_stays_closed(self):
  v=bconfig();ref={'value':v,'sha256':'a'*64}
  context={'research_configuration':v,'manifest':{'identity':{'research_configuration':ref}},'input_version':'b'*64,'expression_originals':{'source':b'synthetic'}}
  with patch('producer.expression_b_structural_v1.fixed_b',return_value={'sha256':'c'*64,'scheme':'STRUCTURAL_AST_WITH_EXACT_EMBEDDED_TEXT_V1','python_ast_version':'3.14'}):
   catalogue=C.research_catalogue(None,context)
  self.assertEqual(len(catalogue['identity']['members']),1)
  member=catalogue['identity']['members'][0];self.assertEqual(member['row']['param_id'],'QFExpressionPanel');self.assertTrue(R._unsupported_expression_member(member))
  self.assertEqual(member['mechanism_semantic_sha256'],'UNKNOWN');self.assertEqual(member['mechanism_source_sha256'],C.EXPRESSION_B_SOURCE_SHA256)
  self.assertEqual(member['mechanism_structural_sha256'],'c'*64)
 def test_planner_refuses_b_without_fixed_originals(self):
  f=Fixture.FreshCatalogue('test_fresh_reserves_original_queue_once_and_keeps_old_D24');f.setUp();self.addCleanup(f.doCleanups)
  S.atomic(f.root/C.NODE_RESEARCH_PATH,bconfig())
  with self.assertRaisesRegex(ValueError,'input_expression_b_original_changed'):I.make_native_plan(f.root,f.at)

class PreparedBPlan(unittest.TestCase):
 def test_prepared_identity_rebuild_and_reject_wrong_structure(self):
  v=bconfig();member={'legacy_param_id':'QFExpressionPanel','pair':PAIRS[0], 'member_id':'m',
      'mechanism_semantic_sha256':'UNKNOWN','mechanism_structural_sha256':'c'*64,'mechanism_source_sha256':S.digest(b'source')}
  catalogue={'catalogue_id':'catalogue','identity':{'members':[member]}}
  context={'research_configuration':v,'expression_originals':{'source':b'source','profile':{},'packet':b'p','pit':b'i','config':b'c'}}
  structural={'sha256':'c'*64,'scheme':'STRUCTURAL_AST_WITH_EXACT_EMBEDDED_TEXT_V1','python_ast_version':'3.14'}
  renderer={'source_sha256':'d'*64,'source':'source','strategy_class':'QFThinX'}
  with patch('producer.expression_b_structural_v1.fixed_b',return_value=structural), patch.object(C,'research_pair',return_value=context), patch.object(R,'_fresh_input',return_value=({'fee':.0035},{'criteria':'original'})), patch.object(R,'_expression_isolated_renderer',return_value=renderer), patch.object(R,'_local_binding',return_value={'input_version':'b'*64}):
   first=R._expression_b_prepared_plan(context,catalogue,member)
   self.assertEqual(first,R._expression_b_prepared_plan(context,catalogue,member))
   self.assertEqual(first['history_status'],'UNKNOWN_NOT_RESET');self.assertEqual(first['qualification'],'NOT_GRANTED')
   bad=dict(member,mechanism_structural_sha256='f'*64)
   with self.assertRaisesRegex(ValueError,'expression_b_prepared_identity'):
    R._expression_b_prepared_plan(context,{'catalogue_id':'catalogue','identity':{'members':[bad]}},bad)
   with self.assertRaisesRegex(ValueError,'expression_b_prepared_catalogue'):
    R._expression_b_prepared_plan(context,catalogue,bad)

class NativeBPlan(unittest.TestCase):
 def test_exact_history_match_is_retest_and_unmatched_remains_unknown(self):
  v=bconfig();member={'legacy_param_id':'QFExpressionPanel','pair':PAIRS[0],'member_id':'m',
      'mechanism_source_sha256':'e'*64}
  catalogue={'catalogue_id':'a'*64,'identity':{'members':[member]}}
  context={'research_configuration':v,'manifest':{'identity':{'research_configuration':{'sha256':'b'*64,'value':v}}}}
  economic={'execution_config':{},'timerange':'20260115-20260228','data_sha256':{'BTC':'c'*64},
      'engine':'2026.11','engine_manifest_digest':'d'*64}
  prepared={'identity':{'economic':economic,'evaluation':{},'structural':{'sha256':'f'*64}},
      'binding':{'input_version':'b'*64,'evaluation_sha256':'e'*64},'strategy_source':'original',
      'strategy_class':'QFThinNR0123456789abcdef'}
  with patch.object(R,'_expression_b_prepared_plan',return_value=prepared), patch.object(R,'historical_base',return_value={'old':'UNKNOWN'}):
   plan=R._fresh_candidate(None,context,catalogue,member,{},{});self.assertEqual(plan['historical_dedup'],'UNKNOWN')
   self.assertEqual(len(plan['history_queries']),1)
   found=R._fresh_candidate(None,context,catalogue,member,{}, {tuple(plan['history_queries'][0]):{'receipt':'fixture'}})
   self.assertEqual(found['historical_dedup'],'RETEST');self.assertEqual(found['history_matches'],[{'receipt':'fixture'}])
