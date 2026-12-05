"""Synthetic contract checks do not represent a registered item or signed receipt."""
import copy,hashlib,unittest
from unittest.mock import patch
from producer import fine_analysis_plan_v1 as P

class FinePlan(unittest.TestCase):
 def setUp(self):
  self.packet=b'packet';self.config=b'{"fee":0.007}';self.source='class Fake: pass\n';self.body=dict(registration_record_id='r',result_record_id='s',terminal_record_id='t',packet_sha256=hashlib.sha256(self.packet).hexdigest(),strategy_sha256='o',timerange='1768431600-1772236800',fee_multiplier=2,execution_config_sha256=hashlib.sha256(self.config).hexdigest(),economic_qualification='NOT_GRANTED')
  self.req=dict(self.body,request_id=P.Bridge.F.digest(self.body),isolated_originals={},selection_minimum_trades=1)
  self.context={'research_configuration':{'research_expression_b':True,'research_expression_variant':'F8_DECISION_ONLY_V1','fee_per_side':0.0035},'expression_originals':{'packet':self.packet,'config':self.config}}
  self.member={'legacy_param_id':'QFExpressionPanelF8'};self.catalogue={'identity':{'members':[self.member]}}
  self.prepared={'plan_id':'p','identity':{'strategy_sha256':hashlib.sha256(self.source.encode()).hexdigest(),'economic':{'timerange':'20260115-20260228'}},'strategy_source':self.source}
  lineage=patch.object(P,'_funding_lineage',return_value={'scope':'synthetic'});lineage.start();self.addCleanup(lineage.stop)
  for obj,name,value in [(P.Bridge,'request_for_terminal',self.req),(P.R,'local_context',self.context),(P.R,'_fresh_catalogue',self.catalogue),(P.R,'_expression_b_prepared_plan',self.prepared)]:
   patcher=patch.object(obj,name,return_value=value);patcher.start();self.addCleanup(patcher.stop)
 def test_terminal_bound_and_no_grant(self):
  plan=P.prepare('/synthetic','experiment','input');self.assertEqual(plan['identity']['terminal_record_id'],'t');self.assertEqual(plan['state'],'PREPARED_UNREGISTERED');self.assertEqual(plan['qualification'],'NOT_GRANTED')
  first=plan['plan_id'];self.body['terminal_record_id']='other';self.req.update(self.body,request_id=P.Bridge.F.digest(self.body));self.assertNotEqual(P.prepare('/synthetic','experiment','input')['plan_id'],first)
 def test_foreign_packet_and_missing_member_rejected(self):
  self.context['expression_originals']['packet']=b'other'
  with self.assertRaisesRegex(ValueError,'fine_analysis_original_packet_changed'):P.prepare('/synthetic','experiment','input')
  self.context['expression_originals']['packet']=self.packet;self.catalogue['identity']['members']=[]
  with self.assertRaisesRegex(ValueError,'fine_analysis_catalogue_identity'):P.prepare('/synthetic','experiment','input')
 def test_request_or_rendered_source_tamper_rejected(self):
  self.req['terminal_record_id']='bad'
  with self.assertRaisesRegex(ValueError,'fine_analysis_request_identity'):P.prepare('/synthetic','experiment','input')
  self.req['terminal_record_id']='t';self.prepared['strategy_source']='changed'
  with self.assertRaisesRegex(ValueError,'fine_analysis_source_changed'):P.prepare('/synthetic','experiment','input')
 def test_shifted_execution_window_and_cost_are_rejected(self):
  for interval in ('1768428000-1772236800','1768435200-1772236800','1768431600-1772240400'):
   self.body['timerange']=interval;self.req.update(self.body,request_id=P.Bridge.F.digest(self.body))
   with self.assertRaisesRegex(ValueError,'fine_analysis_window_or_cost_changed'):P.prepare('/synthetic','experiment','input')
  self.body['timerange']='1768431600-1772236800';self.body['fee_multiplier']=1;self.req.update(self.body,request_id=P.Bridge.F.digest(self.body))
  with self.assertRaisesRegex(ValueError,'fine_analysis_window_or_cost_changed'):P.prepare('/synthetic','experiment','input')
 def test_bad_original_config_or_fee_rejected(self):
  self.context['expression_originals']['config']=b'{}'
  with self.assertRaisesRegex(ValueError,'fine_analysis_original_config_changed'):P.prepare('/synthetic','experiment','input')
  self.context['expression_originals']['config']=self.config;self.context['research_configuration']['fee_per_side']=0.003
  with self.assertRaisesRegex(ValueError,'fine_analysis_fee_changed'):P.prepare('/synthetic','experiment','input')
