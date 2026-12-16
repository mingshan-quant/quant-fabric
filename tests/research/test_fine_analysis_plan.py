"""Synthetic contract checks do not represent a registered item or signed receipt."""
import copy,hashlib,unittest
from unittest.mock import patch
from qf.research.fine import fine_analysis_plan_v1 as P
import tempfile
from pathlib import Path

class GenericDiagnosticIdentity(unittest.TestCase):
 def test_snapshot_source_change_changes_diagnostic_identity(self):
  with tempfile.TemporaryDirectory() as name:
   root=Path(name)
   for path in ('producer/expression_generic_analysis_child_v1.py','producer/expression_snapshot_v1.py',
                'producer/backtest_observation.py','producer/node_runtime_v1.py','producer/analysis_gate_v1.py',
                'producer/research_funding_clock.py','producer/funding_source_lineage_v1.py','runner/research_item.py'):
    file=root/path;file.parent.mkdir(parents=True,exist_ok=True);file.write_text('original\n')
   before=P._generic_diagnostic_sources(root);(root/'producer/expression_snapshot_v1.py').write_text('changed\n')
   after=P._generic_diagnostic_sources(root)
   self.assertNotEqual(before['producer/expression_snapshot_v1.py'],after['producer/expression_snapshot_v1.py'])
   self.assertNotEqual(P.Bridge.F.digest({'diagnostic_sources':before}),P.Bridge.F.digest({'diagnostic_sources':after}))

class FinePlan(unittest.TestCase):
 def setUp(self):
  self.packet=b'packet';self.config=b'{"fee":0.007}';self.source='class Fake: pass\n';self.body=dict(registration_record_id='r',result_record_id='s',terminal_record_id='t',packet_sha256=hashlib.sha256(self.packet).hexdigest(),strategy_sha256='o',timerange='1768431600-1772236800',fee_multiplier=2,execution_config_sha256=hashlib.sha256(self.config).hexdigest(),economic_qualification='NOT_GRANTED')
  self.req=dict(self.body,request_id=P.Bridge.F.digest(self.body),isolated_originals={},selection_minimum_trades=1)
  self.context={'research_configuration':{'research_expression_b':True,'research_expression_variant':'F8_DECISION_ONLY_V1','fee_per_side':0.0035},'expression_originals':{'packet':self.packet,'config':self.config}}
  self.member={'legacy_param_id':'QFExpressionPanelF8'};self.catalogue={'identity':{'members':[self.member]}}
  self.prepared={'plan_id':'p','identity':{'strategy_sha256':hashlib.sha256(self.source.encode()).hexdigest(),'economic':{'timerange':'20260115-20260228'},'evaluation':{'scope':'synthetic'},'structural':{'scheme':'synthetic','sha256':'same'}},'strategy_source':self.source}
  lineage=patch.object(P,'_funding_lineage',return_value={'scope':'synthetic'});lineage.start();self.addCleanup(lineage.stop)
  for obj,name,value in [(P.Bridge,'request_for_terminal',self.req),(P.R,'local_context',self.context),(P.R,'_fresh_catalogue',self.catalogue),(P.R,'_expression_b_prepared_plan',self.prepared)]:
   patcher=patch.object(obj,name,return_value=value);patcher.start();self.addCleanup(patcher.stop)
 def test_terminal_bound_and_no_grant(self):
  plan=P.prepare('/synthetic','experiment','input');self.assertEqual(plan['identity']['terminal_record_id'],'t');self.assertEqual(plan['state'],'PREPARED_UNREGISTERED');self.assertEqual(plan['qualification'],'NOT_GRANTED')
  first=plan['plan_id'];science=plan['identity']['scientific_identity_sha256'];self.body['terminal_record_id']='other';self.req.update(self.body,request_id=P.Bridge.F.digest(self.body));other=P.prepare('/synthetic','experiment','input');self.assertNotEqual(other['plan_id'],first);self.assertEqual(other['identity']['scientific_identity_sha256'],science)
 def test_resource_budget_does_not_create_new_science_identity(self):
  self.prepared['identity']['evaluation']['budget']={'per_stage_wall_seconds':300}
  before=P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256']
  self.prepared['identity']['evaluation']['budget']={'per_stage_wall_seconds':10}
  self.assertEqual(P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256'],before)
 def test_comment_changes_exact_source_but_not_structural_identity(self):
  before=P.prepare('/synthetic','experiment','input');self.prepared['strategy_source']+='# comment\n'
  self.prepared['identity']['strategy_sha256']=hashlib.sha256(self.prepared['strategy_source'].encode()).hexdigest()
  after=P.prepare('/synthetic','experiment','input');self.assertNotEqual(after['plan_id'],before['plan_id']);self.assertEqual(after['identity']['scientific_identity_sha256'],before['identity']['scientific_identity_sha256'])
 def test_dependency_data_clock_and_decorator_are_distinct(self):
  from producer import expression_b_structural_v1 as Structural
  a=Structural.structure(b'def f(x):\n return helper(x)\n')
  b=Structural.structure(b'@staticmethod\ndef f(x):\n return helper(x)\n')
  self.assertNotEqual(a['sha256'],b['sha256'])
  self.prepared['identity']['structural']=a
  self.prepared['identity']['economic'].update(execution_config={'external_parameter':1,'dependency_sha256':'a'},data_sha256={'pair':'a'})
  self.prepared['identity']['evaluation']['clock']='1h'
  before=P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256']
  for key,value in [('external_parameter',2),('dependency_sha256','b')]:
   cfg=self.prepared['identity']['economic']['execution_config'];old=cfg[key];cfg[key]=value
   self.assertNotEqual(P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256'],before);cfg[key]=old
  self.prepared['identity']['economic']['data_sha256']['pair']='b'
  self.assertNotEqual(P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256'],before)
  self.prepared['identity']['economic']['data_sha256']['pair']='a';self.prepared['identity']['evaluation']['clock']='4h'
  self.assertNotEqual(P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256'],before)
  self.prepared['identity']['evaluation']['clock']='1h';self.prepared['identity']['structural']=b
  self.assertNotEqual(P.prepare('/synthetic','experiment','input')['identity']['scientific_identity_sha256'],before)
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

class PitRebuild(unittest.TestCase):
 def test_expected_lineage_only_and_missing_futures_rejected(self):
  import json,tempfile
  from pathlib import Path
  from producer import expression_pit_lineage_v1 as Pit
  with tempfile.TemporaryDirectory() as directory:
   base=Path(directory).resolve();(base/'futures').mkdir();bar=base/'futures/BTC_USDT_USDT-1h-futures.json';bar.write_bytes(b'[]')
   profile={'pins':{'manifest':'m','packet':'p','pit':'i','original_source':'s'},'pit_lineage_sha256':'expected'}
   context={'config':{'datadir':str(base)},'expression_originals':{'profile':json.dumps(profile).encode(),'packet':json.dumps({'pool':['BTCUSDT']}).encode(),'pit':b'pit','source':b'source'}}
   with patch.object(P,'prepare',return_value={'plan_id':'plan'}),patch.object(P.R,'local_context',return_value=context),patch.object(Pit,'validate',return_value={'lineage_sha256':'expected'}) as validate:
    result=P.verify_pit('/synthetic','experiment','input','/manifest');self.assertEqual(result['pit_projection'],'VERIFIED');self.assertEqual(result['manifest_authority'],'UNVERIFIED');self.assertEqual(result['qualification'],'NOT_GRANTED')
    validate.return_value={'lineage_sha256':'other'}
    with self.assertRaisesRegex(ValueError,'fine_analysis_pit_lineage_changed'):P.verify_pit('/synthetic','experiment','input','/manifest')
    bar.unlink()
    with self.assertRaisesRegex(ValueError,'fine_analysis_pit_futures_changed'):P.verify_pit('/synthetic','experiment','input','/manifest')
